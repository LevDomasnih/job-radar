"""Progressive navigation, private prefetch validation and native fallbacks."""
from browser_helpers import reveal_navigation
import asyncio
import os
import re

from fastapi.testclient import TestClient
import pytest

from job_radar.platform import sessions
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_browser import dashboard_server
from test_dashboard import platform, sign_in


def test_prefetch_is_read_only_and_context_requires_the_current_session_and_csrf(platform):
    db, key, alice, bob = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        client.get('/?view=new')
        with Store(db) as store:
            before = store.db.execute('SELECT last_seen_at FROM session_devices WHERE user_id=?', (alice,)).fetchone()[0]
        response = client.get('/?view=applied', headers={'X-Job-Radar-Prefetch': '1'})
        assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
        assert f'data-workspace-user="{alice}"' in response.text
        with Store(db) as store:
            assert store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?', (alice,)).fetchone()[0] == 'view=new'
            assert store.db.execute('SELECT last_seen_at FROM session_devices WHERE user_id=?', (alice,)).fetchone()[0] == before
        assert client.post('/navigation/context', data={'destination': '/?view=applied'}).status_code == 403
        assert client.post('/navigation/context', data={'csrf': csrf, 'destination': '/'}, headers={'origin': 'https://untrusted.example'}).status_code == 403
        for target in ['https://evil.example/', '/export', '//evil.example/', '/?reset=1']:
            assert client.post('/navigation/context', data={'csrf': csrf, 'destination': target}).status_code == 400
        result = client.post('/navigation/context', data={'csrf': csrf, 'destination': '/?view=applied', 'user_id': bob})
        assert result.status_code == 200 and result.json()['owner'] == alice
        assert result.headers['cache-control'] == 'no-store'
        assert len(result.json()['ui']) == 16
        with Store(db) as store:
            assert store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?', (alice,)).fetchone()[0] == 'view=applied'
            assert not store.db.execute('SELECT 1 FROM workspace_state WHERE user_id=?', (bob,)).fetchone()
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        sign_in(client, 'bob@example.test')
        assert client.post('/navigation/context', data={'csrf': csrf, 'destination': '/preferences'}).status_code == 403
        client.cookies.clear()
        assert client.post('/navigation/context', data={'csrf': csrf, 'destination': '/'}, follow_redirects=False).status_code == 303


def browser_page(playwright, origin, platform, width=1440, javascript=True, engine='chromium'):
    with Store(platform[0]) as store:
        token = sessions.issue(store, platform[2])
    browser = getattr(playwright,engine).launch()
    context = browser.new_context(viewport={'width': width, 'height': 900}, java_script_enabled=javascript)
    context.add_cookies([{'name': 'jr_session', 'value': token, 'url': origin}])
    page = context.new_page()
    page.set_default_timeout(10000)
    page.goto(origin)
    return browser, context, page


def sidebar(page, path, width=1440):
    reveal_navigation(page, path).click()


browser_check = pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Opt-in navigation browser checks')


@pytest.mark.browser
@browser_check
@pytest.mark.parametrize('width', [390, 1440])
def test_navigation_preserves_shell_history_forms_and_filter_context(platform, width):
    from playwright.sync_api import expect, sync_playwright
    with dashboard_server(platform) as origin, sync_playwright() as pw:
        browser, context, page = browser_page(pw, origin, platform, width)
        errors, documents = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: documents.append(request.url) if request.is_navigation_request() else None)
        page.evaluate('window.navigationMarker = 42; window.originalSidebar = document.querySelector(".sidebar")')
        if width < 800:
            page.get_by_label('Opportunity view', exact=True).select_option(label='All positions')
        else:
            page.get_by_role('link', name='All positions', exact=True).click()
        expect(page).to_have_url(re.compile(r'view=all'))
        page.get_by_label('Search role or company', exact=True).fill('backend')
        page.get_by_role('button', name='Filter', exact=True).click()
        expect(page).to_have_url(re.compile(r'q=backend'))
        page.get_by_role('link', name='Senior Backend Engineer', exact=True).click()
        expect(page).to_have_url(origin + '/jobs/1')
        page.locator('.back-link').click()
        expect(page).to_have_url(re.compile(r'view=all.*q=backend'))
        sidebar(page, '/preferences', width)
        expect(page.get_by_role('heading', name='Your profile.', exact=True)).to_be_visible()
        page.locator('.profile-tabs a[href="/preferences/experience"]').click()
        field = page.get_by_label('Additional experience', exact=True)
        field.fill('Private unsaved navigation draft')
        dialogs = []
        page.once('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        sidebar(page, '/criteria', width)
        assert field.input_value() == 'Private unsaved navigation draft'
        assert '/preferences' in page.url
        page.once('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.accept()))
        sidebar(page, '/criteria', width)
        expect(page.get_by_role('heading', name='Evaluation criteria.', exact=True)).to_be_visible()
        assert len(dialogs) == 2
        new = page.locator('form[action="/criteria/new"]')
        new.locator('[data-criterion-kind]').select_option('label')
        expect(new.locator('div[data-kind-fields="label"]')).to_be_visible()
        new.locator('[data-criterion-kind]').select_option('requirement')
        expect(new.locator('div[data-kind-fields="label"]')).to_be_hidden()
        page.evaluate('window.scrollTo(0, 600)')
        page.wait_for_timeout(150)
        position = page.evaluate('scrollY')
        sidebar(page, '/companies', width)
        expect(page).to_have_url(origin + '/companies')
        page.go_back()
        expect(page).to_have_url(origin + '/criteria')
        expect(page.get_by_role('heading', name='Evaluation criteria.', exact=True)).to_be_visible()
        # Mobile menu expansion itself changes layout/scroll; desktop preserves it.
        if width >= 800:
            page.wait_for_function('expected => Math.abs(scrollY - expected) < 5', arg=position)
        page.go_forward()
        expect(page.get_by_role('heading', name='Company notes.', exact=True)).to_be_visible()
        assert page.evaluate('window.navigationMarker === 42 && window.originalSidebar === document.querySelector(".sidebar")')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not documents and not errors, (documents, errors)
        browser.close()


@pytest.mark.browser
@browser_check
def test_intent_prefetch_avoids_slow_render_but_revalidates_identity_on_click(platform):
    from playwright.sync_api import expect, sync_playwright
    app = create_app(platform[0], platform[1])
    calls = []

    @app.middleware('http')
    async def slow_view(request, call_next):
        if request.url.path == '/preferences' and request.headers.get('x-job-radar-navigation'):
            calls.append(request.headers.get('x-job-radar-prefetch', ''))
            await asyncio.sleep(.6)
        return await call_next(request)

    with dashboard_server(platform, app=app) as origin, sync_playwright() as pw:
        browser, context, page = browser_page(pw, origin, platform)
        page.evaluate('window.navigationMarker=42')
        link = reveal_navigation(page, '/preferences')
        with page.expect_response(lambda response: '/preferences' in response.url and response.request.headers.get('x-job-radar-prefetch') == '1'):
            link.hover()
        page.evaluate('''() => {
            window.clickStarted = 0;
            document.addEventListener('click', () => window.clickStarted = performance.now(), true);
            new MutationObserver(() => window.navigationMs = performance.now() - window.clickStarted)
                .observe(document.getElementById('main-content'), {childList: true});
        }''')
        link.click()
        expect(page).to_have_url(origin + '/preferences')
        assert page.evaluate('window.navigationMs') < 400
        assert calls == ['1'], calls
        assert page.evaluate('window.navigationMarker') == 42
        # A ready prefetch from Alice must never be rendered under Bob's cookie.
        with page.expect_response(lambda response: '/criteria' in response.url and response.request.headers.get('x-job-radar-prefetch') == '1'):
            page.locator('#main-navigation a[href="/criteria"]').hover()
        with Store(platform[0]) as store:
            other = sessions.issue(store, platform[3])
        context.add_cookies([{'name': 'jr_session', 'value': other, 'url': origin}])
        page.locator('#main-navigation a[href="/criteria"]').click()
        expect(page).to_have_url(origin + '/criteria')
        page.wait_for_function('expected => document.body.dataset.workspaceUser === expected', arg=platform[3])
        assert page.evaluate('window.navigationMarker') is None
        browser.close()


@pytest.mark.browser
@browser_check
def test_rapid_navigation_and_network_failure_keep_the_current_view_and_draft(platform):
    from playwright.sync_api import expect, sync_playwright
    app = create_app(platform[0], platform[1])

    @app.middleware('http')
    async def slow_view(request, call_next):
        if request.url.path == '/criteria':
            await asyncio.sleep(.6)
        return await call_next(request)

    with dashboard_server(platform, app=app) as origin, sync_playwright() as pw:
        browser, context, page = browser_page(pw, origin, platform)
        page.evaluate('window.navigationMarker=42')
        page.locator('#main-navigation a[href="/criteria"]').evaluate('a => a.click()')
        page.locator('#main-navigation a[href="/companies"]').evaluate('a => a.click()')
        expect(page).to_have_url(origin + '/companies')
        page.wait_for_timeout(750)
        expect(page.get_by_role('heading', name='Company notes.', exact=True)).to_be_visible()
        sidebar(page, '/preferences')
        expect(page).to_have_url(origin + '/preferences')
        page.locator('.profile-tabs a[href="/preferences/experience"]').click()
        expect(page).to_have_url(origin + '/preferences/experience')
        draft = page.get_by_label('Additional experience', exact=True)
        page.locator('#main-navigation a[href="/criteria"]').evaluate('a => a.click()')
        draft.fill('Keep this private draft after a network failure')
        page.once('dialog', lambda dialog: dialog.dismiss())
        sidebar(page, '/companies')
        page.wait_for_timeout(750)
        assert page.url == origin + '/preferences/experience'
        assert draft.input_value() == 'Keep this private draft after a network failure'
        page.route('**/criteria', lambda route: route.abort())
        page.once('dialog', lambda dialog: dialog.accept())
        sidebar(page, '/criteria')
        expect(page.locator('[data-navigation-status]')).to_contain_text('current page is still here')
        assert draft.input_value() == 'Keep this private draft after a network failure'
        assert page.url == origin + '/preferences/experience'
        page.unroute('**/criteria')
        page.once('dialog', lambda dialog: dialog.accept())
        page.get_by_role('link', name='Try again', exact=True).click()
        expect(page).to_have_url(origin + '/criteria')
        expect(page.locator('[data-navigation-status]')).to_be_hidden()
        assert page.evaluate('window.navigationMarker') == 42
        browser.close()


@pytest.mark.browser
@browser_check
@pytest.mark.parametrize('case', ['expired', 'release', 'no-javascript'])
def test_auth_release_and_no_javascript_fall_back_to_normal_navigation(platform, case):
    from playwright.sync_api import expect, sync_playwright
    with dashboard_server(platform) as origin, sync_playwright() as pw:
        browser, context, page = browser_page(pw, origin, platform, javascript=case != 'no-javascript')
        if case != 'no-javascript':
            page.evaluate('window.navigationMarker=42')
        if case == 'expired':
            with Store(platform[0]) as store:
                sessions.revoke(store, platform[2])
            sidebar(page, '/account')
            expect(page).to_have_url(re.compile('/login'))
            expect(page.get_by_role('button', name='Sign in', exact=True)).to_be_visible()
        else:
            if case == 'release':
                def new_release(route):
                    response = route.fetch()
                    body = re.sub(r'(<meta name="job-radar-ui" content=")[^"]+', r'\g<1>new-deployment', response.text())
                    route.fulfill(response=response, body=body)
                page.route('**/preferences', new_release)
            sidebar(page, '/preferences')
            expect(page).to_have_url(origin + '/preferences')
            expect(page.get_by_role('heading', name='Your profile.', exact=True)).to_be_visible()
        if case != 'no-javascript':
            assert page.evaluate('window.navigationMarker') is None
        browser.close()
