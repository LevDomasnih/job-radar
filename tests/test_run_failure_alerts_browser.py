"""Native and enhanced views of private actionable run failures."""
import os
from pathlib import Path

import pytest

from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import platform, PASSWORD
from test_run_failure_alerts import setup, fail_run


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width,javascript',[(320,False),(1440,True)])
def test_credential_guidance_and_failed_run_notice(platform,width,javascript):
    from playwright.sync_api import sync_playwright, expect
    db,key,alice,_=platform
    output=Path('/tmp/job-radar-failure-alerts-browser');output.mkdir(exist_ok=True)
    with Store(db) as store:
        setup(store,key,alice)
        identity,_,_=fail_run(store,key,alice,status=401,body={'error':{'message':'API key expired'}})
    with dashboard_server(platform) as origin,sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page(viewport={'width':width,'height':1000},java_script_enabled=javascript)
        page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        with page.expect_event('load'):page.get_by_role('button',name='Sign in',exact=True).click()
        page.goto(origin+'/overview')
        notice=page.locator('section[aria-labelledby="run-failure-heading"]')
        expect(notice).to_contain_text('API key has expired')
        expect(notice.get_by_role('link',name='Review run',exact=False)).to_have_attribute('href','/runs/'+identity)
        assert notice.evaluate("e=>getComputedStyle(e).borderInlineStartColor") == 'rgb(255, 77, 90)'
        for size in ['100%','200%']:
            page.evaluate('(s)=>document.documentElement.style.fontSize=s',size)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(output/f'overview-{width}.png'),full_page=True)
        page.goto(origin+'/connections?section=keys')
        expect(page.get_by_text('Key expired',exact=True)).to_be_visible()
        link=page.get_by_role('link',name='separate OpenRouter API key',exact=True)
        expect(link).to_have_attribute('href','https://openrouter.ai/settings/keys')
        expect(page.get_by_text('small spending limit',exact=False)).to_be_visible()
        for size in ['100%','200%']:
            page.evaluate('(s)=>document.documentElement.style.fontSize=s',size)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.screenshot(path=str(output/f'connections-{width}.png'),full_page=True)
        page.goto(origin+'/runs/'+identity)
        expect(page.locator('[data-live=run-summary] .run-error')).to_contain_text('Your OpenRouter API key has expired.')
        assert 'failure_code:' not in page.locator('main').inner_text()
        browser.close()
