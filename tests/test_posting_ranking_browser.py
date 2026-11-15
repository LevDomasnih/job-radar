"""Offline browser surfaces for the advertised-fit rubric and optional company annotations."""
import os
from pathlib import Path

import pytest

from test_browser import dashboard_server
from test_dashboard import platform, PASSWORD
from job_radar.platform.models import RETIRED_CRITERION_IDS


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER')!='1',reason='Explicit offline browser check')
@pytest.mark.parametrize('width',[375,1440])
def test_posting_fit_preferences_and_claim_notices_are_readable(platform,width):
    from playwright.sync_api import sync_playwright
    directory=Path('/tmp/job-radar-posting-ranking');directory.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin,sync_playwright() as playwright:
        browser=playwright.chromium.launch()
        page=browser.new_page(viewport={'width':width,'height':1000})
        page.goto(origin+'/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password',exact=True).fill(PASSWORD)
        page.get_by_role('button',name='Sign in',exact=True).click()
        for path,name in [('/preferences','priorities'),('/criteria','criteria'),('/jobs/1','job'),('/companies/1','company')]:
            page.goto(origin+path)
            if name=='priorities':
                assert page.locator('.weight-row').count()==3
                assert 'Company tier combines' not in page.locator('body').inner_text()
                for cid in RETIRED_CRITERION_IDS:assert page.locator('[name=weight_'+cid+']').count()==0
            if name=='job':assert page.locator('.posting-notice').is_visible()
            if name=='company':
                assert not page.get_by_label('Engineering quality · 0–10',exact=True).is_visible()
                assert page.get_by_label('New company note',exact=True).is_visible()
            for size in ['100%','200%']:
                page.evaluate('(size)=>document.documentElement.style.fontSize=size',size)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(path,width,size)
            page.evaluate("document.documentElement.style.fontSize=''")
            page.screenshot(path=str(directory/f'{name}-{width}.png'),full_page=True)
        browser.close()
