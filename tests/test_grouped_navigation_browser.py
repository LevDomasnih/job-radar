"""Daily navigation remains direct while setup and session controls stay reachable."""
import os
import re

import pytest

from browser_helpers import submit_native, open_navigation_group, reveal_navigation
from job_radar.platform import sessions
from job_radar.platform.store import Store
from test_browser import dashboard_server
from test_dashboard import PASSWORD, platform


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser flow')
@pytest.mark.parametrize('width', [320, 375, 1440])
@pytest.mark.parametrize('javascript', [True, False])
def test_daily_views_disclosures_history_and_session_access(browser_factory, browser_artifacts, platform, width, javascript):
    from playwright.sync_api import expect

    with Store(platform[0]) as store:
        token = sessions.issue(store, platform[2])
    with dashboard_server(platform) as origin:
        browser = browser_factory("webkit" if width == 375 else "chromium")
        context = browser.new_context(viewport={'width': width, 'height': 844}, java_script_enabled=javascript)
        context.add_cookies([{'name': 'jr_session', 'value': token, 'url': origin}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin + '/overview')
        if width >= 800 or not javascript:
            expect(page.locator('[data-menu]')).to_be_hidden()
        elif width < 800 and javascript:
            geom = page.evaluate('''() => {
                const s = document.querySelector('.sidebar');
                const w = document.querySelector('.workspace');
                const p = document.querySelector('.primary-navigation');
                const h = document.querySelector('.main-content h1');
                const sr = s.getBoundingClientRect();
                const wr = w.getBoundingClientRect();
                const pr = p.getBoundingClientRect();
                return {
                    htmlOverflow: getComputedStyle(document.documentElement).overflowY,
                    bodyOverflow: getComputedStyle(document.body).overflowY,
                    sidebarPos: getComputedStyle(s).position,
                    sidebarBottom: sr.bottom,
                    workspaceOverflow: getComputedStyle(w).overflowY,
                    workspaceTop: wr.top,
                    workspaceBottom: wr.bottom,
                    workspaceOverflowX: w.scrollWidth <= w.clientWidth,
                    headingTop: h.getBoundingClientRect().top,
                    navPos: getComputedStyle(p).position,
                    navTop: pr.top,
                    navTransform: getComputedStyle(p).transform,
                };
            }''')
            assert geom['htmlOverflow'] == 'hidden' and geom['bodyOverflow'] == 'hidden', geom
            assert geom['sidebarPos'] == 'relative' and geom['navPos'] == 'fixed', geom
            assert geom['navTransform'] == 'none', geom
            assert geom['workspaceOverflow'] == 'auto' and geom['workspaceOverflowX'], geom
            assert geom['workspaceTop'] >= geom['sidebarBottom'] - 1, geom
            assert geom['workspaceBottom'] <= geom['navTop'] + 1, geom
            assert geom['headingTop'] >= geom['sidebarBottom'] - 1, geom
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
        assert page.locator('[data-navigation-group="customization"]').evaluate('element => element.open') == javascript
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
        if javascript:
            for path in ['/connections', '/position-notes', '/overview']:
                reveal_navigation(page, path).click()
                expect(page).to_have_url(origin+path)
                assert page.locator('[data-navigation-group]').evaluate_all('groups => groups.every(group => group.open)')
                if width < 800:
                    # Mobile drawer auto-closes on navigation so the destination view is immediately visible.
                    expect(menu).to_have_attribute('aria-expanded', 'false')
                    if path == '/connections':
                        expect(menu).to_have_class(re.compile(r'\bhas-active\b'))
                        expect(page.locator('.mobile-section-nav a.active')).to_have_attribute('href', '/connections')
                    elif path == '/overview':
                        expect(menu).not_to_have_class(re.compile(r'\bhas-active\b'))
            # Explicitly closing a group survives navigation and a full reload.
            if width < 800 and menu.get_attribute('aria-expanded') != 'true':
                menu.click()
            page.locator('[data-navigation-group="execution"] > summary').click()
            reveal_navigation(page, '/account').click()
            expect(page).to_have_url(origin+'/account')
            page.reload()
            expect(page.locator('[data-navigation-group="execution"]')).not_to_have_attribute('open','')
            saved=page.evaluate("JSON.parse(sessionStorage.getItem('jr-navigation-v1'))")
            assert set(saved)=={'owner','open','more'}
            assert saved['owner']==platform[2] and set(saved['open'])=={'customization','notes','settings'}
            if width < 800:
                # Mobile drawer never restores stuck-open on reload and closes on Escape.
                expect(menu).to_have_attribute('aria-expanded', 'false')
                menu.click()
                expect(menu).to_have_attribute('aria-expanded', 'true')
                page.keyboard.press('Escape')
                expect(menu).to_have_attribute('aria-expanded', 'false')
                menu.click()
                expect(menu).to_have_attribute('aria-expanded', 'true')
            for group in ['customization','notes','settings']:
                expect(page.locator(f'[data-navigation-group="{group}"]')).to_have_attribute('open','')
            # A native mutation also reloads the document without losing accordion group state.
            page.goto(origin+'/account')
            submit_native(page,page.get_by_role('button',name='Save timezone',exact=True))
            expect(page.get_by_text('Changes saved.',exact=True)).to_be_visible()
            for group in ['customization','notes','settings']:
                expect(page.locator(f'[data-navigation-group="{group}"]')).to_have_attribute('open','')
            expect(page.locator('[data-navigation-group="execution"]')).not_to_have_attribute('open','')
        for scale in ['100%', '200%']:
            page.evaluate('value => document.documentElement.style.fontSize = value', scale)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, javascript, scale)
            if width < 800 and javascript and menu.get_attribute('aria-expanded') != 'true':
                menu.click()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, javascript, scale, 'drawer')
            expect(page.get_by_role('button', name='Sign out', exact=True)).to_be_visible()
            if width < 800 and javascript and menu.get_attribute('aria-expanded') == 'true':
                menu.click()
        page.evaluate('document.documentElement.style.fontSize = "100%"')
        if javascript:
            page.goto(origin + '/overview')
            output = browser_artifacts
            output.mkdir(exist_ok=True)
            page.screenshot(path=str(output / f'overview-{width}.png'), full_page=True)
            if width == 375:
                touch_ctx = browser.new_context(viewport={'width': 375, 'height': 844}, is_mobile=True, has_touch=True)
                touch_ctx.add_cookies([{'name': 'jr_session', 'value': token, 'url': origin}])
                touch_page = touch_ctx.new_page()
                touch_page.goto(origin + '/')
                expect(touch_page.locator('.primary-navigation')).to_be_visible()
                search_input = touch_page.locator('input[name="q"]')
                search_input.focus()
                expect(touch_page.locator('.primary-navigation')).to_be_hidden()
                search_input.blur()
                expect(touch_page.locator('.primary-navigation')).to_be_visible()
                touch_ctx.close()
            open_navigation_group(page, 'settings')
        page.get_by_role('button', name='Sign out', exact=True).click()
        expect(page).to_have_url(origin + '/login')
        page.get_by_label('Email address').fill('bob@example.test')
        page.get_by_label('Password', exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button', name='Sign in', exact=True))
        expect(page.locator('#main-navigation')).to_be_visible()
        assert page.locator('nav a[href="/admin"]').count() == 0
        if javascript:
            assert page.locator('[data-navigation-group]').evaluate_all('groups => groups.every(group => !group.open)')
            expect(menu).to_have_attribute('aria-expanded','false')
        assert not errors


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser flow')
@pytest.mark.parametrize('case',['blocked','invalid','other-owner'])
def test_menu_storage_failure_or_untrusted_state_keeps_navigation_usable(browser_factory,platform,case):
    from playwright.sync_api import expect
    with Store(platform[0]) as store:
        token=sessions.issue(store,platform[2])
    with dashboard_server(platform) as origin:
        context=browser_factory('chromium').new_context()
        context.add_cookies([{'name':'jr_session','value':token,'url':origin}])
        if case=='blocked':
            context.add_init_script("Object.defineProperty(window, 'sessionStorage', {get() {throw new Error('Storage blocked');}})")
        elif case=='invalid':
            context.add_init_script("sessionStorage.setItem('jr-navigation-v1', '{invalid')")
        else:
            context.add_init_script("sessionStorage.setItem('jr-navigation-v1', JSON.stringify({owner:'another-owner',open:['customization','execution','notes','settings'],more:true}))")
        page=context.new_page()
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(origin+'/overview')
        assert page.locator('[data-navigation-group]').evaluate_all('groups => groups.every(group => !group.open)')
        open_navigation_group(page,'notes')
        open_navigation_group(page,'execution')
        reveal_navigation(page,'/companies').click()
        expect(page).to_have_url(origin+'/companies')
        expect(page.locator('[data-navigation-group="execution"]')).to_have_attribute('open','')
        assert not errors
