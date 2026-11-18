"""Daily navigation remains direct while setup and session controls stay reachable."""
import os
from pathlib import Path

import pytest

from browser_helpers import open_navigation_group, reveal_navigation
from job_radar.platform import sessions
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import PASSWORD, platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser flow')
@pytest.mark.parametrize('width', [320, 375, 1440])
@pytest.mark.parametrize('javascript', [True, False])
def test_daily_views_disclosures_history_and_session_access(platform, width, javascript):
    from playwright.sync_api import expect, sync_playwright

    with Store(platform[0]) as store:
        token = sessions.issue(store, platform[2])
    with dashboard_server(platform) as origin, sync_playwright() as pw:
        browser = (pw.webkit if width == 375 else pw.chromium).launch()
        context = browser.new_context(viewport={'width': width, 'height': 844}, java_script_enabled=javascript)
        context.add_cookies([{'name': 'jr_session', 'value': token, 'url': origin}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin + '/overview')
        if width >= 800 or not javascript:
            expect(page.locator('[data-menu]')).to_be_hidden()
        daily = page.locator('.primary-navigation a')
        assert daily.count() == 4
        for link in daily.all():
            expect(link).to_be_visible()
        expect(page.locator('nav a[aria-current="page"]')).to_have_attribute('href', '/overview')
        expect(page.locator('nav a[href="/preferences"]')).to_be_hidden()
        page.evaluate('window.originalSidebar = document.querySelector(".sidebar")')
        # Daily views need no menu expansion, including on phones.
        reveal_navigation(page, '/tracking').click()
        expect(page).to_have_url(origin + '/tracking')
        # A native navigation can commit its URL before the stylesheet arrives.
        page.wait_for_load_state('load')
        if width < 800 and javascript:
            expect(page.get_by_role('button', name='More', exact=True)).to_have_attribute('aria-expanded', 'false')
        if javascript:
            assert page.evaluate('window.originalSidebar === document.querySelector(".sidebar")')
        # Native summary keyboard interaction works with and without enhancement.
        menu = page.locator('[data-menu]')
        if menu.is_visible():
            menu.click()
        summary = page.locator('[data-navigation-group="customization"] > summary')
        summary.focus()
        page.keyboard.press('Enter')
        expect(page.locator('nav a[href="/preferences"]')).to_be_visible()
        page.locator('nav a[href="/preferences"]').click()
        expect(page).to_have_url(origin + '/preferences')
        assert page.locator('[data-navigation-group="customization"]').evaluate('element => element.open')
        reveal_navigation(page, '/overview').click()
        expect(page).to_have_url(origin + '/overview')
        assert not page.locator('[data-navigation-group="customization"]').evaluate('element => element.open')
        page.go_back()
        expect(page).to_have_url(origin + '/preferences')
        expect(page.get_by_role('heading', name='Your profile.', exact=True)).to_be_visible()
        assert page.locator('[data-navigation-group="customization"]').evaluate('element => element.open')
        reveal_navigation(page, '/companies').click()
        expect(page).to_have_url(origin + '/companies')
        assert page.locator('[data-navigation-group="notes"]').evaluate('element => element.open')
        reveal_navigation(page, '/account').click()
        expect(page).to_have_url(origin + '/account')
        assert page.locator('[data-navigation-group="settings"]').evaluate('element => element.open')
        open_navigation_group(page, 'settings')
        expect(page.locator('nav a[href="/admin"]')).to_be_visible()
        # Enlarged text and all expanded groups must remain usable without clipping.
        for group in ['customization', 'execution', 'notes']:
            open_navigation_group(page, group)
        for scale in ['100%', '200%']:
            page.evaluate('value => document.documentElement.style.fontSize = value', scale)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, javascript, scale)
            expect(page.get_by_role('button', name='Sign out', exact=True)).to_be_visible()
        page.evaluate('document.documentElement.style.fontSize = "100%"')
        if javascript:
            page.goto(origin + '/overview')
            output = Path('/tmp/job-radar-grouped-navigation')
            output.mkdir(exist_ok=True)
            page.screenshot(path=str(output / f'overview-{width}.png'), full_page=True)
            open_navigation_group(page, 'settings')
        page.get_by_role('button', name='Sign out', exact=True).click()
        expect(page).to_have_url(origin + '/login')
        page.get_by_label('Email address').fill('bob@example.test')
        page.get_by_label('Password', exact=True).fill(PASSWORD)
        page.get_by_role('button', name='Sign in', exact=True).click()
        expect(page.locator('#main-navigation')).to_be_visible()
        assert page.locator('nav a[href="/admin"]').count() == 0
        assert not errors
        browser.close()
