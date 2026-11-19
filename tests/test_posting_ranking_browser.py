from browser_helpers import submit_native
"""Offline browser surfaces for the advertised-fit rubric and optional company annotations."""
import os

import pytest

from test_browser import dashboard_server
from test_dashboard import platform, PASSWORD


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width',[375,1440])
def test_posting_fit_preferences_and_claim_notices_are_readable(browser_factory, browser_artifacts, platform,width):
    directory=browser_artifacts;directory.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin:
        browser=browser_factory("chromium")
        page=browser.new_page(viewport={'width':width,'height':1000})
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button',name='Sign in',exact=True))
        for path,name in [('/weights','priorities'),('/criteria','criteria'),('/jobs/1','job'),('/companies/1','company')]:
            page.goto(origin+path)
            if name=='priorities':
                assert page.locator('.weight-row').count()==3
                assert 'Company tier combines' not in page.locator('body').inner_text()
            if name=='company':
                assert not page.get_by_label('Engineering quality · 0–10',exact=True).is_visible()
                assert page.get_by_label('New company note',exact=True).is_visible()
            for size in ['100%','200%']:
                page.evaluate('(size)=>document.documentElement.style.fontSize=size',size)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(path,width,size)
            page.evaluate("document.documentElement.style.fontSize=''")
            page.screenshot(path=str(directory/f'{name}-{width}.png'),full_page=True)
