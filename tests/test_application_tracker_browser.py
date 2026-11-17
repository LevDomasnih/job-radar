"""Offline application updates and responsive cumulative/outcome charts."""
import os
from pathlib import Path

import pytest
from browser_helpers import reveal_navigation, submit_native

from job_radar.platform import applications as tracker
from job_radar.platform.store import Store
from test_application_tracker import state, change, past
from test_browser import dashboard_server
from test_dashboard import platform, PASSWORD


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1', reason='Explicit offline browser check')
@pytest.mark.parametrize('width', [320, 375, 1440])
def test_application_tracking_funnel_and_outcomes(platform, row, width):
    from playwright.sync_api import sync_playwright, expect
    path, key, alice, bob = platform
    output = Path('/tmp/job-radar-application-browser'); output.mkdir(exist_ok=True)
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
    with dashboard_server(platform) as origin, sync_playwright() as pw:
        browser = (pw.webkit if width==375 else pw.chromium).launch()
        context = browser.new_context(viewport={'width': width, 'height': 1000})
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page = context.new_page()
        errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password', exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button', name='Sign in', exact=True))
        page.goto(origin+'/jobs/1')
        submit_native(page, page.get_by_role('button', name='Mark applied', exact=True))
        panel = page.locator('#application')
        expect(panel.get_by_role('heading', name='Application', exact=True)).to_be_visible()
        submit_native(page, panel.get_by_role('button', name='Interviewing', exact=True))
        expect(panel.locator('.application-tags').get_by_text('Interviewing', exact=True)).to_be_visible()
        panel.locator('details > summary.button').click()
        panel.get_by_label('Outcome', exact=True).select_option('ghosted')
        assert panel.get_by_label('Last stage reached').input_value()=='interviewing'
        panel.get_by_label('Reason (optional)', exact=True).fill('Recruiter stopped replying')
        submit_native(page, panel.get_by_role('button', name='Close application', exact=True))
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
        # Complete the offer flow with automatic, visible Offer-stage selection.
        page.goto(origin+'/jobs/1#application')
        panel=page.locator('#application')
        submit_native(page, panel.get_by_role('button',name='Reopen application',exact=True))
        panel.locator('details > summary.button').click()
        panel.get_by_label('Outcome',exact=True).select_option('offer_accepted')
        assert panel.get_by_label('Last stage reached').input_value()=='offer'
        submit_native(page, panel.get_by_role('button',name='Close application',exact=True))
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
        browser.close()
