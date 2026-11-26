"""Offline application updates and responsive cumulative/outcome charts."""
import os

import pytest
from browser_helpers import reveal_navigation, submit_native, open_application, update_application_stage

from job_radar.platform import applications as tracker
from job_radar.platform.store import Store
from test_application_tracker import state, change, past
from test_browser import dashboard_server
from test_dashboard import platform, PASSWORD


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1', reason='Explicit offline browser check')
@pytest.mark.parametrize('width', [320, 375, 1440])
def test_manual_application_create_edit_and_native_fallback(browser_factory, browser_artifacts, platform, width):
    from playwright.sync_api import expect
    with dashboard_server(platform) as origin:
        browser = browser_factory('webkit' if width == 375 else 'chromium')
        context = browser.new_context(viewport={'width': width, 'height': 1000})
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page = context.new_page()
        errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password', exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button', name='Sign in', exact=True))
        page.goto(origin+'/tracking')
        page.evaluate('window.__manualNavigationMarker=1')
        page.get_by_role('link', name='Add application', exact=True).click()
        expect(page.get_by_role('heading', name='Add application.', exact=True)).to_be_visible()
        assert page.evaluate('window.__manualNavigationMarker') == 1
        page.get_by_label('Position', exact=True).fill('Platform engineer — private referral and distributed infrastructure')
        page.get_by_label('Company', exact=True).fill('External company')
        page.get_by_label('Job link (optional)', exact=True).fill('https://external.example.test/jobs/7')
        page.get_by_label('Applied on', exact=True).fill(past(10))
        page.get_by_label('Current stage', exact=True).select_option('interviewing')
        page.get_by_label('Note (optional)', exact=True).fill('Met the team through a colleague')
        for scale in ['100%', '200%']:
            page.evaluate('(scale)=>document.documentElement.style.fontSize=scale', scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), (width, scale, 'create')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(browser_artifacts/f'manual-create-{width}.png'), full_page=True)
        submit_native(page, page.get_by_role('button', name='Add application', exact=True))
        expect(page.get_by_text('Manually added', exact=True)).to_be_visible()
        expect(page.locator('#application [aria-current=step]')).to_contain_text('Interviewing')
        page.locator('.application-maintenance > summary').click()
        page.get_by_text('Edit position details', exact=True).click()
        page.get_by_label('Position', exact=True).fill('Corrected platform engineer')
        page.get_by_label('Job link (optional)', exact=True).fill('')
        submit_native(page, page.get_by_role('button', name='Save position details', exact=True))
        expect(page.get_by_role('heading', name='Corrected platform engineer', exact=True)).to_be_visible()
        expect(page.get_by_role('link', name='Open job link →')).to_have_count(0)
        panel = page.locator('#application')
        update_application_stage(page,'offer')
        panel.locator('.application-controls').get_by_role('button',name='Close application',exact=True).click()
        close_dialog = page.locator('#close-application-dialog')
        expect(close_dialog).to_be_visible()
        expect(close_dialog.get_by_label('Reason',exact=True)).to_have_value('')
        assert not panel.get_by_role('button',name='Proceed to Offer →',exact=True).count()
        close_dialog.get_by_role('button',name='Close application',exact=True).click()
        expect(close_dialog.get_by_label('Reason',exact=True)).to_be_visible()
        expect(panel.get_by_role('button',name='Reopen application',exact=True)).to_have_count(0)
        close_dialog.get_by_label('Reason', exact=True).select_option('offer_accepted')
        submit_native(page, close_dialog.get_by_role('button', name='Close application', exact=True))
        expect(panel.locator('.application-tags').get_by_text('Offer accepted', exact=True)).to_be_visible()
        expect(panel.get_by_label('Application note',exact=True)).to_be_visible()
        expect(panel.get_by_label('Private notes',exact=True)).to_be_visible()
        expect(panel.get_by_label('Company note',exact=True)).to_be_visible()
        for scale in ['100%', '200%']:
            page.evaluate('(scale)=>document.documentElement.style.fontSize=scale', scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), (width, scale, 'detail')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(browser_artifacts/f'manual-detail-{width}.png'), full_page=True)
        reveal_navigation(page, '/tracking').click()
        page.get_by_role('link', name='Offer · 1', exact=True).click()
        expect(page.locator('.application-card').get_by_text('Corrected platform engineer', exact=True)).to_be_visible()
        plain_context = browser.new_context(java_script_enabled=False, viewport={'width': width, 'height': 1000})
        plain_context.add_cookies(context.cookies())
        plain = plain_context.new_page()
        plain.goto(origin+'/tracking/new')
        plain.get_by_label('Position', exact=True).fill('Native application')
        plain.get_by_label('Company', exact=True).fill('Referral company')
        plain.get_by_label('Application date unknown', exact=True).check()
        submit_native(plain, plain.get_by_role('button', name='Add application', exact=True))
        expect(plain.get_by_role('heading', name='Native application', exact=True)).to_be_visible()
        expect(plain.locator('#application').get_by_text('Applied · date unknown', exact=False)).to_be_visible()
        update_application_stage(plain,'screening')
        plain.locator('summary').filter(has_text='Close application').click()
        plain.get_by_label('Reason',exact=True).select_option('withdrawn')
        plain.get_by_label('Note (optional)',exact=True).fill('Changed priorities')
        submit_native(plain,plain.get_by_role('button',name='Close application',exact=True))
        expect(plain.locator('.application-tags').get_by_text('Withdrawn',exact=True)).to_be_visible()
        expect(plain.locator('.application-progress')).to_contain_text('Changed priorities')
        assert not errors, errors
    with Store(platform[0]) as store:
        assert len(tracker.records(store, platform[2])) == 2
        assert not tracker.records(store, platform[3])
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1', reason='Explicit offline browser check')
@pytest.mark.parametrize('width', [320, 375, 1440])
def test_application_tracking_funnel_and_outcomes(browser_factory, browser_artifacts, platform, row, width):
    from playwright.sync_api import expect
    path, key, alice, bob = platform
    output = browser_artifacts; output.mkdir(exist_ok=True)
    with Store(path) as store:
        for index in range(2, 8):
            store.upsert(row | {'public_slug': f'long-application-{index}', 'title': 'Senior platform engineer — distributed infrastructure, observability and developer experience ' + str(index)}, 'S01')
        store.db.commit()
        for job in range(2, 8):
            state(store, alice, job)
            change(store, alice, 'details', job, applied_on=past(10), next_action='Follow up with recruiter about the platform role', follow_up_on=past(1))
        change(store, alice, 'progress', 2, stage='screening', stage_on=past(6))
        change(store, alice, 'close', 3, stage='interviewing', outcome='rejected', closed_on=past(2))
        change(store, alice, 'close', 4, stage='offer', outcome='offer_accepted', closed_on=past(2))
        change(store, alice, 'progress', 5, stage='interviewing', stage_on=past(4))
        change(store, alice, 'close', 6, stage='offer', outcome='offer_declined', closed_on=past(2))
        change(store, alice, 'close', 7, stage='screening', outcome='withdrawn', closed_on=past(2))
    with dashboard_server(platform) as origin:
        browser = browser_factory("webkit" if width == 375 else "chromium")
        context = browser.new_context(viewport={'width': width, 'height': 1000})
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page = context.new_page()
        errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password', exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button', name='Sign in', exact=True))
        page.goto(origin+'/jobs/1')
        submit_native(page, page.get_by_role('button', name='Want to apply', exact=True))
        submit_native(page, page.get_by_role('button', name='Mark applied', exact=True))
        open_application(page)
        panel = page.locator('#application')
        expect(panel.get_by_role('heading', name='Senior Backend Engineer', exact=True)).to_be_visible()
        page.screenshot(path=str(output/f'application-actions-{width}.png'),full_page=True)
        update_application_stage(page,'interviewing')
        expect(panel.locator('[aria-current=step]')).to_contain_text('Interviewing')
        panel.locator('.application-controls').get_by_role('button',name='Close application',exact=True).click()
        close_dialog = page.locator('#close-application-dialog')
        expect(close_dialog).to_be_visible()
        close_dialog.get_by_label('Reason', exact=True).select_option('ghosted')
        expect(close_dialog.get_by_label('Reason',exact=True).locator('option[value=offer_accepted]')).to_have_count(0)
        close_dialog.get_by_label('Note (optional)', exact=True).fill('Recruiter stopped replying')
        page.screenshot(path=str(output/f'application-close-{width}.png'),full_page=True)
        submit_native(page, close_dialog.get_by_role('button', name='Close application', exact=True))
        expect(panel.locator('.application-tags').get_by_text('Ghosted', exact=True)).to_be_visible()
        page.evaluate('window.__applicationNavigationMarker=1')
        reveal_navigation(page, '/tracking').click()
        expect(page.get_by_role('heading', name='Tracking.', exact=True)).to_be_visible()
        assert page.evaluate('window.__applicationNavigationMarker')==1
        for view,label in [('active','In progress'),('ghosted','Ghosted'),('offer','Offer'),('insights','Insights')]:
            page.locator('nav[aria-label="Tracking views"] a').filter(has_text=label).click()
            if view=='insights':expect(page.get_by_role('heading', name='Application funnel', exact=True)).to_be_visible()
            if view=='ghosted':expect(page.locator('.application-card').get_by_text('Ghosted', exact=True)).to_be_visible()
            for scale in ['100%','200%']:
                page.evaluate('(scale)=>document.documentElement.style.fontSize=scale',scale)
                if not page.evaluate('document.documentElement.scrollWidth<=innerWidth'):
                    page.screenshot(path=str(output/f'overflow-{view}-{width}.png'),full_page=True)
                    overflow=page.evaluate('''[...document.querySelectorAll('body *')].map(e=>({tag:e.tagName,classes:e.className,name:e.getAttribute('name'),x:e.getBoundingClientRect().x,right:e.getBoundingClientRect().right,width:e.getBoundingClientRect().width})).filter(e=>e.right>innerWidth+.5&&e.width>0)''')
                    pytest.fail(str((width,view,scale,overflow[-20:])))
            page.evaluate('document.documentElement.style.fontSize="100%"')
            page.screenshot(path=str(output/f'{view}-{width}.png'), full_page=True)
        # Reach Offer explicitly before recording its outcome.
        page.goto(origin+'/jobs/1#application')
        open_application(page)
        panel=page.locator('#application')
        submit_native(page, panel.get_by_role('button',name='Reopen application',exact=True))
        update_application_stage(page,'offer')
        panel.locator('.application-controls').get_by_role('button',name='Close application',exact=True).click()
        close_dialog = page.locator('#close-application-dialog')
        expect(close_dialog).to_be_visible()
        close_dialog.get_by_label('Reason',exact=True).select_option('offer_accepted')
        expect(panel.get_by_role('button',name='Proceed to Offer →',exact=True)).to_have_count(0)
        submit_native(page, close_dialog.get_by_role('button',name='Close application',exact=True))
        expect(panel.locator('.application-tags').get_by_text('Offer accepted',exact=True)).to_be_visible()
        panel.locator('details').evaluate_all('items=>items.forEach(item=>item.open=true)')
        for scale in ['100%','200%']:
            page.evaluate('(scale)=>document.documentElement.style.fontSize=scale',scale)
            assert panel.evaluate('e=>e.scrollWidth<=e.clientWidth'), (width,scale,'application panel')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(output/f'application-detail-{width}.png'),full_page=True)
        # Normal links/forms still work with no JavaScript enhancement.
        fallback=browser.new_context(java_script_enabled=False,viewport={'width':width,'height':1000})
        fallback.add_cookies(context.cookies())
        plain=fallback.new_page();plain.goto(origin+'/applications?view=closed')
        expect(plain.get_by_role('heading',name='Tracking.',exact=True)).to_be_visible()
        assert not errors,errors
        with Store(path) as store:
            assert tracker.get(store,alice,1)['outcome']=='offer_accepted'
            assert tracker.get(store,bob,1) is None
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
