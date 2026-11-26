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
        page.get_by_role('link',name='Posting evaluation →',exact=True).click()
        page.get_by_label('Status',exact=True).select_option('ignore')
        submit_native(page, page.get_by_role('button',name='Save changes',exact=True))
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
        expect(page.get_by_role('heading',name='Connections & budget.',exact=True)).to_be_visible()
        assert page.locator('[data-navigation-group="execution"]').evaluate('element=>element.open')
        assert not errors
        with Store(db) as store:
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
