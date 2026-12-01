"""The user explicitly selects, applies and tracks a job across distinct workspaces."""
import os

import pytest

from browser_helpers import reveal_navigation, submit_native, update_application_stage
from job_radar.platform import sessions
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import platform
from test_opportunity_workspaces import evaluated_pool


def choose(page, name, label, width, javascript):
    if width<=800 and javascript and name!='Tracking':
        page.get_by_label('Matches view' if name=='Matches' else 'Opportunity view',exact=True).select_option(label=label)
    else:
        page.locator(f'nav[aria-label="{name} views"]').get_by_role('link',name=label,exact=name!='Tracking').click()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline workspace flow')
@pytest.mark.parametrize('width',[375,1440])
@pytest.mark.parametrize('javascript',[True,False])
def test_select_apply_track_and_ignore_without_changing_ai_results(browser_factory, browser_artifacts, platform,evaluated_pool,width,javascript):
    from playwright.sync_api import expect
    db,_,alice,_=platform
    with Store(db) as store:token=sessions.issue(store,alice)
    output=browser_artifacts;output.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin:
        browser=browser_factory("webkit" if width == 375 else "chromium")
        context=browser.new_context(viewport={'width':width,'height':900},java_script_enabled=javascript)
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        context.add_cookies([{'name':'jr_session','value':token,'url':origin}])
        page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(origin+'/?view=processed')
        expect(page.locator('.job-card')).to_have_count(6)
        if width >= 1440:
            metrics = page.locator('.job-card').evaluate_all('''cards => {
                const firstTwo = cards.slice(0, 2);
                return firstTwo.map(card => ({
                    tagsTop: card.querySelector('.job-tags').getBoundingClientRect().top,
                    cardBottom: card.querySelector('.card-bottom').getBoundingClientRect().bottom,
                    actionsBottom: card.querySelector('.quick-status').getBoundingClientRect().bottom
                }));
            }''')
            assert abs(metrics[0]['tagsTop'] - metrics[1]['tagsTop']) < 1
            assert abs(metrics[0]['cardBottom'] - metrics[1]['cardBottom']) < 1
            assert abs(metrics[0]['actionsBottom'] - metrics[1]['actionsBottom']) < 1
        for label in ['AI match','Needs human review','Ignored','Want to apply']:
            expect(page.locator('.card-top').get_by_text(label,exact=True).first).to_be_visible()
        stale_card=page.locator('.job-card').filter(has=page.get_by_role('link',name='stale-role',exact=True))
        expect(stale_card.locator('.job-tags').get_by_text('Posting has updates',exact=True)).to_be_visible()
        approved=page.locator('.job-card').filter(has=page.get_by_role('link',name='approved-role',exact=True))
        expect(approved.locator('.card-arrow')).to_have_count(0)
        expect(approved.locator('.match-evidence')).to_have_css('opacity','0')
        if width>=1024:
            approved.locator('.match-number').hover()
            expect(approved.locator('.match-evidence')).to_have_css('opacity','1')
        expect(approved.get_by_role('button',name='Mark applied',exact=True)).to_have_count(0)
        page.screenshot(path=str(output/f'processed-{width}-{javascript}.png'),full_page=True)
        submit_native(page, approved.get_by_role('button',name='Want to apply',exact=True))
        reveal_navigation(page,'/matches').click()
        expect(page.get_by_role('heading',name='Want to Apply.',exact=True)).to_be_visible()
        page.get_by_label('Search role or company',exact=True).fill('approved')
        if not javascript:
            page.get_by_role('button',name='Filter',exact=True).click()
        expect(page.locator('.job-card')).to_have_count(1)
        shortlist_card=page.locator('.job-card').first
        expect(shortlist_card.get_by_role('button',name='Back to inbox',exact=True)).to_have_count(0)
        expect(shortlist_card.get_by_role('button',name='Want to apply',exact=False)).to_have_count(0)
        expect(shortlist_card.get_by_role('button',name='Mark applied',exact=True)).to_be_visible()
        expect(shortlist_card.locator('[data-remove-trigger]')).to_be_visible()
        if javascript:
            shortlist_card.locator('.job-excerpt').click()
        else:
            page.get_by_role('link',name='approved-role',exact=True).click()
        expect(page.locator('.back-link')).to_contain_text('Want to Apply')
        expect(page.locator('#main-navigation a[aria-current="page"]')).to_have_attribute('href','/matches')
        page.get_by_label('Private notes',exact=True).fill('Check product scope before applying.')
        if javascript:
            page.get_by_label('Private notes',exact=True).blur()
            expect(page.locator('#position-notes [data-note-status]')).to_have_text('Saved')
        else:
            submit_native(page, page.get_by_role('button',name='Save position note',exact=True))
        page.locator('.back-link').click()
        expect(page.get_by_label('Search role or company',exact=True)).to_have_value('approved')
        submit_native(page, page.locator('.job-card').get_by_role('button',name='Mark applied',exact=True))
        reveal_navigation(page,'/tracking').click()
        expect(page.locator('.application-card')).to_have_count(1)
        page.screenshot(path=str(output/f'applied-{width}-{javascript}.png'),full_page=True)
        reveal_navigation(page,'/tracking').click()
        expect(page.get_by_role('heading',name='Tracking.',exact=True)).to_be_visible()
        page.get_by_role('link',name='approved-role',exact=True).click()
        expect(page.locator('.back-link')).to_contain_text('Tracking')
        panel=page.locator('#application')
        update_application_stage(page,'screening')
        expect(panel.locator('[aria-current=step]')).to_contain_text('Screening')
        if javascript:
            panel.locator('.application-controls').get_by_role('button',name='Close application',exact=True).click()
            close_dialog=page.locator('#close-application-dialog')
            close_dialog.get_by_label('Reason',exact=True).select_option('ghosted')
            submit_native(page, close_dialog.get_by_role('button',name='Close application',exact=True))
        else:
            panel.locator('summary').filter(has_text='Close application').click()
            panel.get_by_label('Reason',exact=True).select_option('ghosted')
            submit_native(page, panel.get_by_role('button',name='Close application',exact=True))
        page.locator('.back-link').click()
        choose(page,'Tracking','Ghosted',width,javascript)
        expect(page.locator('.application-card')).to_have_count(1)
        page.screenshot(path=str(output/f'ghosted-{width}-{javascript}.png'),full_page=True)
        if javascript:page.evaluate('window.splitNavigationMarker=1')
        reveal_navigation(page,'/matches').click()
        expect(page.get_by_role('heading',name='Want to Apply.',exact=True)).to_be_visible()
        if javascript:assert page.evaluate('window.splitNavigationMarker')==1
        reveal_navigation(page,'/tracking').click()
        page.get_by_role('link',name='approved-role',exact=True).click()
        page.locator('details.application-maintenance > summary').click()
        page.locator('.application-remove [data-remove-trigger]').click()
        if javascript:
            submit_native(page, page.locator('#remove-dialog').get_by_role('button',name='Delete & ignore',exact=True))
        else:
            submit_native(page, page.locator('.application-remove .trash-fallback').get_by_role('button',name='Delete & ignore',exact=True))
        reveal_navigation(page,'/matches').click()
        reveal_navigation(page,'/').click()
        choose(page,'Inbox','Ignored',width,javascript)
        expect(page.get_by_role('link',name='approved-role',exact=True)).to_be_visible()
        reveal_navigation(page,'/').click()
        choose(page,'Inbox','Processed',width,javascript)
        expect(page.locator('.job-card')).to_have_count(6)
        expect(page.locator('.card-top').get_by_text('AI match',exact=True).first).to_be_visible()
        expect(page.locator('.card-top').get_by_text('Ignored',exact=True).first).to_be_visible()
        for path in ['/?view=processed','/?view=ignore','/tracking?view=ghosted','/tracking?view=offer','/tracking?view=insights']:
            page.goto(origin+path)
            for scale in ['100%','200%']:
                page.evaluate('value=>document.documentElement.style.fontSize=value',scale)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(path,width,javascript,scale)
            page.evaluate('document.documentElement.style.fontSize="100%"')
        reveal_navigation(page,'/runs').click()
        expect(page.get_by_role('heading',name='Runs & delivery.',exact=True)).to_be_visible()
        assert page.locator('[data-navigation-group="execution"]').evaluate('element=>element.open')
        reveal_navigation(page,'/connections').click()
        expect(page.get_by_role('heading',name='Connectors.',exact=True)).to_be_visible()
        assert page.locator('[data-navigation-group="execution"]').evaluate('element=>element.open')
        for path, heading in [('/schedule', 'Schedule.'), ('/evaluation', 'Collection.'), ('/evaluation?section=ai', 'AI evaluation.'), ('/budget', 'Budget.')]:
            reveal_navigation(page, path).click()
            expect(page.get_by_role('heading', name=heading, exact=True)).to_be_visible()
            assert page.locator('[data-navigation-group="execution"]').evaluate('element=>element.open')
        assert not errors
        with Store(db) as store:
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline workspace flow')
def test_review_triage_note_alignment_and_detail_notice_alignment(browser_factory, platform, row):
    from playwright.sync_api import expect
    from job_radar.platform.evaluation import evaluation_key
    from job_radar.platform.models import Assessment, BenefitFlag, Finding
    from job_radar.platform.results import save_evaluation
    from test_opportunity_workspaces import add_job

    db, _, alice, _ = platform
    with Store(db) as store:
        settings = store.settings(alice)
        settings.product_anti_interests = 'old-school banks'
        store.save_settings(alice, settings)
        short_id = add_job(store, row, 'Backend Developer')
        long_id = add_job(
            store,
            row,
            'Staff Product Engineer (Backend / Full Stack) | Python, TypeScript, AWS | High Ownership, 0 to 1 Product Builds | Europe Fully Remote',
        )
        for jid, summary, caution in [
            (
                short_id,
                'Short backend summary.',
                BenefitFlag(value='yes', confidence=0.9, evidence=['p1'], reason='Overlaps stated anti-interest in old-school banks.'),
            ),
            (
                long_id,
                'Much longer backend-leaning full-stack B2B product engineering role owning APIs, cloud systems, distributed services, and customer-facing applications across teams.',
                BenefitFlag(),
            ),
        ]:
            job_row = dict(store.db.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone())
            assessment = Assessment(
                findings=[
                    Finding(criterion_id='location', value='unknown', confidence=0.5, evidence=['p1'], reason='Remote eligibility for Germany is not explicitly confirmed.'),
                    Finding(criterion_id='engineering_role', value='met', confidence=0.9, evidence=['p1'], reason='Backend fit.'),
                    Finding(criterion_id='technical_fit', value=8.0, confidence=0.9, evidence=['p1'], reason='Strong stack fit.'),
                    Finding(criterion_id='language_fit', value='not_applicable', confidence=0.9, evidence=['p1'], reason='No mandatory language.'),
                ],
                position_summary=summary,
                product_caution=caution,
                stage='complete',
            )
            save_evaluation(store, alice, job_row, evaluation_key(job_row, settings), assessment, settings)
        token = sessions.issue(store, alice)

    with dashboard_server(platform) as origin:
        browser = browser_factory('chromium')
        context = browser.new_context(viewport={'width': 1440, 'height': 900})
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
        context.add_cookies([{'name': 'jr_session', 'value': token, 'url': origin}])
        page = context.new_page()
        page.goto(origin + '/?view=review')
        expect(page.locator('.job-card')).to_have_count(2)

        card_metrics = page.locator('.job-card').evaluate_all('''cards => cards.map(card => ({
            triageTop: card.querySelector('.triage-note').getBoundingClientRect().top,
            tagsTop: card.querySelector('.job-tags').getBoundingClientRect().top,
            items: Array.from(card.querySelectorAll('.triage-note-list li')).map(li => {
                const r = li.getBoundingClientRect();
                return { top: r.top, bottom: r.bottom };
            })
        }))''')
        # Upper borders of the orange review blocks and tags align across the row
        assert abs(card_metrics[0]['triageTop'] - card_metrics[1]['triageTop']) < 1
        assert abs(card_metrics[0]['tagsTop'] - card_metrics[1]['tagsTop']) < 1
        # Card with two reasons stacks them on separate lines
        multi = next(m for m in card_metrics if len(m['items']) == 2)
        assert multi['items'][1]['top'] >= multi['items'][0]['bottom'] - 0.5

        # On Job Detail, "Why this needs human review" aligns at the top with "Position note"
        page.goto(f'{origin}/jobs/{short_id}')
        expect(page.locator('[data-triage-note]')).to_be_visible()
        expect(page.locator('#position-notes')).to_be_visible()
        detail_tops = page.evaluate('''() => ({
            noticeTop: document.querySelector('[data-triage-note]').getBoundingClientRect().top,
            noteTop: document.querySelector('#position-notes').getBoundingClientRect().top,
        })''')
        assert abs(detail_tops['noticeTop'] - detail_tops['noteTop']) < 1

        # Secondary detail disclosures are collapsed by default and Posting summary omits the provider/coverage footer.
        assert page.locator('details.detail-disclosure[open]').count() == 0
        expect(page.locator('.assessment-meta')).to_have_count(0)
        expect(page.locator('#company-notes a', has_text='Company page')).to_be_visible()

        # Labels card keeps AI/system tags static on row 1 while row 2 edits personal CSV on click.
        expect(page.locator('#position-details .label-fallback-form')).to_be_hidden()
        system_row = page.locator('#position-details [data-system-labels-row]')
        label_display = page.locator('#position-details [data-personal-labels-display]')
        label_input = page.locator('#position-details .label-inline-input')
        expect(system_row.locator('.tag', has_text='Product review')).to_be_visible()
        expect(label_display).to_be_visible()
        expect(label_input).to_be_hidden()
        assert label_display.evaluate('el => getComputedStyle(el).cursor') == 'text'
        label_display.click()
        # System row remains visible while editing personal CSV.
        expect(system_row.locator('.tag', has_text='Product review')).to_be_visible()
        expect(label_input).to_be_visible()
        label_input.fill('ask-team, remote-ok')
        label_input.press('Enter')
        expect(label_input).to_be_hidden()
        expect(page.locator('#position-details [data-labels-status]')).to_have_text('Saved')
        expect(system_row.locator('.tag', has_text='Product review')).to_be_visible()
        for tag in ('ask-team', 'remote-ok'):
            expect(label_display.locator('.tag', has_text=tag)).to_be_visible()
        # Escape cancels edits without overwriting saved labels.
        label_display.click()
        label_input.fill('discard-me')
        label_input.press('Escape')
        expect(label_input).to_be_hidden()
        expect(label_display.locator('.tag', has_text='discard-me')).to_have_count(0)
        expect(label_display.locator('.tag', has_text='ask-team')).to_be_visible()

