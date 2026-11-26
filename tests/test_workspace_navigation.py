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
        assert client.get('/?view=new').status_code == 200
        with Store(db) as store:
            assert store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?', (alice,)).fetchone()[0] == ''
        assert client.post('/navigation/context', data={'csrf': csrf, 'destination': '/?view=new'}).status_code == 200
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
            assert store.db.execute('SELECT inbox_query FROM workspace_state WHERE user_id=?', (bob,)).fetchone()[0]==''
            assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        sign_in(client, 'bob@example.test')
        assert client.post('/navigation/context', data={'csrf': csrf, 'destination': '/preferences'}).status_code == 403
        client.cookies.clear()
        assert client.post('/navigation/context', data={'csrf': csrf, 'destination': '/'}, follow_redirects=False).status_code == 303


def browser_page(browser_factory, origin, platform, width=1440, javascript=True, engine='chromium'):
    with Store(platform[0]) as store:
        token = sessions.issue(store, platform[2])
    browser = browser_factory(engine)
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
def test_navigation_preserves_shell_history_forms_and_filter_context(browser_factory, platform, width):
    from playwright.sync_api import expect
    with dashboard_server(platform) as origin:
        browser, context, page = browser_page(browser_factory, origin, platform, width)
        errors, documents = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: documents.append(request.url) if request.is_navigation_request() else None)
        page.evaluate('window.navigationMarker = 42; window.originalSidebar = document.querySelector(".sidebar")')
        if width < 800:
            page.get_by_label('Opportunity view', exact=True).select_option(label='All positions')
        else:
            page.get_by_role('link', name='All positions', exact=True).click()
        expect(page).to_have_url(re.compile(r'view=all'))
        expect(page.get_by_role('button', name='Filter', exact=True)).to_be_hidden()
        page.get_by_label('Sort', exact=True).select_option('newest')
        expect(page).to_have_url(re.compile(r'sort=newest'))
        search_field = page.get_by_label('Search role or company', exact=True)
        search_field.click()
        search_field.fill('backend')
        expect(page).to_have_url(re.compile(r'q=backend'))
        expect(search_field).to_be_focused()
        label_field = page.get_by_label('Label', exact=True)
        label_field.click()
        label_field.fill('nonexistent-label')
        label_field.press('Enter')
        expect(page).to_have_url(re.compile(r'label=nonexistent-label'))
        expect(page.locator('.job-card')).to_have_count(0)
        expect(label_field).to_be_focused()
        label_field.fill('')
        label_field.press('Enter')
        expect(page.locator('.job-card')).to_have_count(1)
        page.get_by_role('link', name='Senior Backend Engineer', exact=True).click()
        expect(page).to_have_url(origin + '/jobs/1')
        page.locator('.back-link').click()
        expect(page).to_have_url(re.compile(r'view=all.*q=backend'))
        sidebar(page, '/preferences', width)
        expect(page.get_by_role('heading', name='Your profile.', exact=True)).to_be_visible()
        page.locator('.profile-tabs a[href="/preferences/experience"]').click()
        field = page.get_by_label('Additional experience', exact=True)
        field.fill('Private unsaved navigation draft')
        dialog = page.locator('#unsaved-dialog')
        sidebar(page, '/criteria', width)
        expect(dialog).to_be_visible()
        dialog.get_by_role('button', name='Stay', exact=True).click()
        expect(dialog).to_be_hidden()
        assert field.input_value() == 'Private unsaved navigation draft'
        assert '/preferences' in page.url
        sidebar(page, '/criteria', width)
        expect(dialog).to_be_visible()
        dialog.get_by_role('button', name='Discard changes', exact=True).click()
        expect(page.get_by_role('heading', name='Evaluation criteria.', exact=True)).to_be_visible()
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

@pytest.mark.browser
@browser_check
def test_intent_prefetch_avoids_slow_render_but_revalidates_identity_on_click(browser_factory, platform):
    from playwright.sync_api import expect
    app = create_app(platform[0], platform[1])
    calls = []

    @app.middleware('http')
    async def slow_view(request, call_next):
        if request.url.path == '/preferences' and request.headers.get('x-job-radar-navigation'):
            calls.append(request.headers.get('x-job-radar-prefetch', ''))
            await asyncio.sleep(.6)
        return await call_next(request)

    with dashboard_server(platform, app=app) as origin:
        browser, context, page = browser_page(browser_factory, origin, platform)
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
        assert calls == ['1'], calls
        assert page.evaluate('window.navigationMarker') == 42
        # A ready prefetch from Alice must never be rendered under Bob's cookie.
        with page.expect_response(lambda response: '/criteria' in response.url and response.request.headers.get('x-job-radar-prefetch') == '1'):
            page.locator('#main-navigation a[href="/criteria"]').hover()
        page.locator('[data-navigation-group="notes"]').evaluate('group => group.open = true')
        page.locator('[data-navigation-group="execution"]').evaluate('group => group.open = true')
        with Store(platform[0]) as store:
            other = sessions.issue(store, platform[3])
        context.add_cookies([{'name': 'jr_session', 'value': other, 'url': origin}])
        page.locator('#main-navigation a[href="/criteria"]').click()
        expect(page).to_have_url(origin + '/criteria')
        page.wait_for_function('expected => document.body.dataset.workspaceUser === expected', arg=platform[3])
        assert page.evaluate('window.navigationMarker') is None
        assert not page.locator('[data-navigation-group="notes"]').evaluate('group => group.open')
        assert not page.locator('[data-navigation-group="execution"]').evaluate('group => group.open')

@pytest.mark.browser
@browser_check
def test_rapid_navigation_and_network_failure_keep_the_current_view_and_draft(browser_factory, platform):
    from playwright.sync_api import expect
    app = create_app(platform[0], platform[1])

    @app.middleware('http')
    async def slow_view(request, call_next):
        if request.url.path == '/criteria':
            await asyncio.sleep(.6)
        return await call_next(request)

    with dashboard_server(platform, app=app) as origin:
        browser, context, page = browser_page(browser_factory, origin, platform)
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
        dialog = page.locator('#unsaved-dialog')
        sidebar(page, '/companies')
        expect(dialog).to_be_visible()
        dialog.get_by_role('button', name='Stay', exact=True).click()
        expect(dialog).to_be_hidden()
        page.wait_for_timeout(300)
        assert page.url == origin + '/preferences/experience'
        assert draft.input_value() == 'Keep this private draft after a network failure'
        page.route('**/criteria', lambda route: route.abort())
        sidebar(page, '/criteria')
        expect(dialog).to_be_visible()
        dialog.get_by_role('button', name='Discard changes', exact=True).click()
        expect(page.locator('[data-navigation-status]')).to_contain_text('current page is still here')
        assert draft.input_value() == 'Keep this private draft after a network failure'
        assert page.url == origin + '/preferences/experience'
        page.unroute('**/criteria')
        page.get_by_role('link', name='Try again', exact=True).click()
        expect(dialog).to_be_visible()
        dialog.get_by_role('button', name='Save changes', exact=True).click()
        expect(page).to_have_url(origin + '/criteria')
        expect(page.locator('[data-navigation-status]')).to_be_hidden()
        assert page.evaluate('window.navigationMarker') == 42
        # Confirm "Save changes" persisted the draft before navigating away.
        page.goto(origin + '/preferences/experience')
        expect(page.get_by_label('Additional experience', exact=True)).to_have_value('Keep this private draft after a network failure')

@pytest.mark.browser
@browser_check
@pytest.mark.parametrize('case', ['expired', 'release', 'no-javascript'])
def test_auth_release_and_no_javascript_fall_back_to_normal_navigation(browser_factory, platform, case):
    from playwright.sync_api import expect
    with dashboard_server(platform) as origin:
        browser, context, page = browser_page(browser_factory, origin, platform, javascript=case != 'no-javascript')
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

@pytest.mark.browser
@browser_check
@pytest.mark.parametrize('engine', ['chromium', 'webkit'])
@pytest.mark.parametrize('mismatch', ['owner', 'ui'])
def test_live_refresh_rejects_a_different_workspace_before_inserting_private_html(browser_factory, platform, engine, mismatch):
    db, key, alice, _ = platform
    with Store(db) as store:
        store.enqueue(alice, 'evaluate')
    with TestClient(create_app(db, key)) as client:
        sign_in(client, 'bob@example.test' if mismatch == 'owner' else 'alice@example.test')
        html = client.get('/runs').text
        if mismatch == 'ui':
            html = re.sub(r'(name="job-radar-ui" content=")[^"]+', r'\g<1>different-deployment', html)
        html = html.replace('data-live="history"', 'data-private-canary="true" data-live="history"')
    with dashboard_server(platform) as origin:
        browser, context, page = browser_page(browser_factory, origin, platform, engine=engine)
        page.clock.install()
        page.goto(origin+'/runs')
        inserted, reloads = [], []
        page.expose_function('recordPrivateInsertion', lambda: inserted.append(True))
        page.evaluate('''new MutationObserver(() => {
            if (document.querySelector('[data-private-canary]')) recordPrivateInsertion();
        }).observe(document.body, {childList:true, subtree:true})''')
        def intercept(route):
            if route.request.headers.get('x-job-radar-refresh'):
                route.fulfill(status=200, content_type='text/html', body=html)
            elif route.request.is_navigation_request():
                reloads.append(True)
                route.abort()
            else:
                route.continue_()
        page.route(origin+'/runs', intercept)
        page.clock.fast_forward(5000)
        for _ in range(100):
            if reloads:break
            page.wait_for_timeout(25)
        assert reloads and not inserted
        context.close()


@pytest.mark.browser
@browser_check
def test_stalled_live_refresh_times_out_and_can_refresh_again(browser_factory, platform):
    from playwright.sync_api import expect
    with Store(platform[0]) as store:
        store.enqueue(platform[2], 'evaluate')
    with dashboard_server(platform) as origin:
        browser, context, page = browser_page(browser_factory, origin, platform)
        page.clock.install()
        page.goto(origin+'/runs')
        requests = []
        def intercept(route):
            if route.request.headers.get('x-job-radar-refresh'):
                requests.append(route)
                if len(requests) > 1:route.continue_()
            else:route.continue_()
        page.route(origin+'/runs', intercept)
        page.clock.fast_forward(5000)
        for _ in range(100):
            if requests:break
            page.wait_for_timeout(10)
        assert len(requests) == 1
        page.clock.fast_forward(11000)
        page.wait_for_timeout(100)  # Let the timed-out response settle and schedule recovery.
        with page.expect_response(lambda response: response.request.headers.get('x-job-radar-refresh')=='1'):
            page.clock.fast_forward(5000)
        assert len(requests) == 2
        context.close()


@pytest.mark.browser
@browser_check
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_edits_before_modules_load_remain_unsaved_drafts(browser_factory, platform,engine):
    from playwright.sync_api import expect
    with dashboard_server(platform) as origin:
        browser,context,page=browser_page(browser_factory,origin,platform,engine=engine)
        pending=[];dialogs=[]
        def hold_module(route):
            pending.append(route)
        page.route('**/workspace-document.js',hold_module)
        with page.expect_request('**/workspace-document.js'):
            page.goto(origin+'/preferences/experience',wait_until='commit')
        field=page.get_by_label('Additional experience',exact=True)
        field.fill('Private draft entered before enhancement loaded')
        assert pending
        assert page.evaluate('!document.documentElement.classList.contains("enhanced")')
        pending.pop().continue_()
        page.wait_for_load_state('load')
        reveal_navigation(page,'/criteria').click()
        dialog=page.locator('#unsaved-dialog')
        expect(dialog).to_be_visible()
        dialog.get_by_role('button',name='Stay',exact=True).click()
        expect(dialog).to_be_hidden()
        expect(page).to_have_url(origin+'/preferences/experience')
        expect(field).to_have_value('Private draft entered before enhancement loaded')
        context.close()
