"""Plain notes and complete company position rows, using native and enhanced navigation."""
import os

import pytest

from browser_helpers import reveal_navigation, submit_native
from job_radar.platform import sessions
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser flow')
@pytest.mark.parametrize('width',[375,1440])
@pytest.mark.parametrize('javascript',[True,False])
def test_notes_from_positions_private_library_and_tracking(browser_factory, browser_artifacts, platform,row,width,javascript):
    from playwright.sync_api import expect
    db,_,alice,bob=platform
    with Store(db) as store:
        job_id,_=store.upsert(row|{'public_slug':'other-position','title':'Platform Engineer — distributed systems, infrastructure and developer tools'},'S01')
        store.db.execute("INSERT INTO user_discoveries VALUES (?,?,'fixture')",(alice,job_id))
        store.db.commit();token=sessions.issue(store,alice)
    directory=browser_artifacts;directory.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin:
        browser=browser_factory("webkit" if width == 375 else "chromium")
        context=browser.new_context(viewport={'width':width,'height':900},java_script_enabled=javascript)
        context.add_cookies([{'name':'jr_session','value':token,'url':origin}])
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(origin+'/companies')
        expect(page.get_by_role('heading',name='No company notes yet.',exact=True)).to_be_visible()
        page.goto(origin+'/jobs/1')
        page.get_by_label('Private notes',exact=True).fill('Ask about on-call coverage.\nMy position-specific question.')
        if javascript:
            page.get_by_label('Private notes',exact=True).blur()
            expect(page.locator('#position-notes [data-note-status]')).to_have_text('Saved')
            expect(page.locator('#position-notes .note-fallback-save')).to_be_hidden()
        else:
            submit_native(page, page.get_by_role('button',name='Save position note',exact=True))
        page.get_by_label('Company note',exact=True).fill('The company builds infrastructure tools.')
        if javascript:
            page.get_by_label('Company note',exact=True).blur()
            expect(page.locator('#company-notes [data-note-status]')).to_have_text('Saved')
            expect(page.locator('#company-notes .note-fallback-save')).to_be_hidden()
        else:
            submit_native(page, page.get_by_role('button',name='Save company note',exact=True))
        page.get_by_label('Company note',exact=True).fill('Ask the recruiter about remote contracts.')
        if javascript:
            page.get_by_label('Company note',exact=True).blur()
            expect(page.locator('#company-notes [data-note-status]')).to_have_text('Saved')
        else:
            submit_native(page, page.get_by_role('button',name='Save company note',exact=True))
        assert page.get_by_label('Private notes',exact=True).input_value().startswith('Ask about on-call')
        if javascript:page.evaluate('window.notesNavigationMarker=1')
        reveal_navigation(page,'/position-notes').click()
        expect(page.locator('.position-row')).to_have_count(1)
        if javascript:assert page.evaluate('window.notesNavigationMarker')==1
        expect(page.locator('#main-navigation a[aria-current="page"]')).to_have_attribute('href','/position-notes')
        page.get_by_role('link',name='Open note',exact=False).click()
        expect(page.locator('.back-link')).to_contain_text('Position notes')
        page.locator('.back-link').click()
        expect(page).to_have_url(origin+'/position-notes')
        reveal_navigation(page,'/companies').click()
        expect(page).to_have_url(origin+'/companies')
        expect(page.locator('.position-row')).to_have_count(1)
        page.get_by_role('link',name='Open note',exact=False).click()
        expect(page.get_by_role('heading',name='Positions',exact=True)).to_be_visible()
        expect(page.locator('.position-row')).to_have_count(2)
        expect(page.locator('#company-notes .note-history-trigger')).to_be_visible()
        page.locator('#company-notes .note-history-trigger').click()
        expect(page.locator('#company-notes .note-version')).to_have_count(2)
        page.locator('#company-notes .note-history-trigger').click()
        page.get_by_label('Company note',exact=True).fill('Recruiter confirmed remote contracts.')
        if javascript:
            page.get_by_label('Company note',exact=True).blur()
            expect(page.locator('#company-notes [data-note-status]')).to_have_text('Saved')
        else:
            submit_native(page, page.get_by_role('button',name='Save company note',exact=True))
        expect(page.get_by_label('Company note',exact=True)).to_have_value('Recruiter confirmed remote contracts.')
        assert page.locator('[name=parent_id],[name=alias_id],[data-company-selector],[name=rating_company_engineering],[name=source_kind]').count()==0
        for scale in ['100%','200%']:
            page.evaluate('scale=>document.documentElement.style.fontSize=scale',scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,javascript,scale)
        page.evaluate('document.documentElement.style.fontSize="100%"')
        # Compare one layout snapshot: viewport scroll anchoring can change
        # between separate protocol round trips after restoring text size.
        boxes=page.locator('.position-row').evaluate_all('''rows=>rows.map(row=>{
            const {x,y,width,height}=row.getBoundingClientRect();return {x,y,width,height};
        })''')
        assert boxes[1]['y']>=boxes[0]['y']+boxes[0]['height']
        assert abs(boxes[0]['width']-boxes[1]['width'])<1
        page.evaluate('document.activeElement?.blur(); window.scrollTo(0,0)')
        page.screenshot(path=str(directory/f'company-{width}-{javascript}.png'),full_page=True)
        page.get_by_role('link',name='Senior Backend Engineer',exact=True).click()
        expect(page.locator('.back-link')).to_contain_text('Company notes')
        submit_native(page, page.get_by_role('button',name='Want to apply',exact=True))
        submit_native(page, page.get_by_role('button',name='Mark applied',exact=True))
        expect(page.get_by_label('Private notes',exact=True)).to_have_value('Ask about on-call coverage.\nMy position-specific question.')
        reveal_navigation(page,'/tracking').click()
        expect(page.locator('nav[aria-label="Tracking views"] a').first).to_contain_text('Applied')
        expect(page.locator('nav[aria-label="Tracking views"] a').first).to_have_attribute('aria-current','page')
        expect(page.locator('.application-card')).to_have_count(1)
        reveal_navigation(page,'/matches').click()
        assert page.locator('nav[aria-label="Matches views"],.mobile-view-picker').count()==0
        page.goto(origin+'/?view=match')
        if width<=800 and javascript:expect(page.get_by_label('Opportunity view',exact=True)).to_have_value('/?view=match')
        else:expect(page.locator('nav[aria-label="Inbox views"] a').first).to_have_text('Selected for you by AI')
        with Store(db) as store:
            token=sessions.issue(store,bob)
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
            assert not store.db.execute('SELECT 1 FROM usage_ledger').fetchone()
        context.clear_cookies();context.add_cookies([{'name':'jr_session','value':token,'url':origin}])
        for path in ['/position-notes','/companies','/jobs/1']:
            page.goto(origin+path)
            assert 'My position-specific question.' not in page.content()
            assert 'Recruiter confirmed remote contracts.' not in page.content()
        assert not errors
