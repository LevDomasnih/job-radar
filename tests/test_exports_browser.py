"""Exports remain native downloads while the menu participates in workspace navigation."""
import json
import os
from pathlib import Path

import pytest

from browser_helpers import reveal_navigation
from job_radar.platform import sessions
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser check')
@pytest.mark.parametrize('width,engine,javascript', [(320, 'chromium', False), (375, 'webkit', True), (1440, 'chromium', True)])
def test_export_menu_downloads_reflow_and_return(platform, width, engine, javascript):
    from playwright.sync_api import expect, sync_playwright
    with Store(platform[0]) as store:
        token = sessions.issue(store, platform[2])
    captures = Path('/tmp/job-radar-exports'); captures.mkdir(exist_ok=True)
    with dashboard_server(platform) as origin, sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        context = browser.new_context(viewport={'width': width, 'height': 1000}, java_script_enabled=javascript, accept_downloads=True)
        context.add_cookies([{'name': 'jr_session', 'value': token, 'url': origin}])
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
        page = context.new_page(); errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin+'/overview')
        expect(page.locator('.window-bar')).to_have_count(0)
        page.evaluate('window.exportNavigationMarker = 1')
        reveal_navigation(page, '/exports').click()
        expect(page).to_have_url(origin+'/exports')
        expect(page.get_by_role('heading', name='Export.', exact=True)).to_be_visible()
        expect(page).to_have_title('Export · Job Radar')
        expect(page.locator('nav a[aria-current="page"]')).to_have_attribute('href', '/exports')
        assert page.locator('[data-navigation-group="settings"]').evaluate('e => e.open')
        if javascript: assert page.evaluate('window.exportNavigationMarker') == 1
        for scale in ('100%', '200%'):
            page.evaluate('scale => document.documentElement.style.fontSize = scale', scale)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, scale)
        page.evaluate('document.documentElement.style.fontSize = "100%"')
        page.screenshot(path=str(captures/f'export-{width}.png'), full_page=True)
        for kind in ('jobs', 'notes', 'executions'):
            with page.expect_download() as event:
                page.get_by_role('link', name=f'Download {kind} (JSON)', exact=True).click()
            download = event.value
            assert download.failure() is None
            assert download.suggested_filename == f'job-radar-{kind}.json'
            content = json.loads(Path(download.path()).read_text())
            assert isinstance(content, dict if kind == 'notes' else list)
            expect(page).to_have_url(origin+'/exports')
        page.evaluate('window.exportReturnMarker = 1')
        reveal_navigation(page, '/overview').click()
        expect(page).to_have_url(origin+'/overview')
        expect(page).to_have_title('Overview · Job Radar')
        if javascript: assert page.evaluate('window.exportReturnMarker') == 1
        page.go_back()
        expect(page).to_have_url(origin+'/exports')
        expect(page.locator('nav a[aria-current="page"]')).to_have_attribute('href', '/exports')
        assert not errors
        browser.close()
