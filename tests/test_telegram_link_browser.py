"""Telegram linking return uses synthetic /start updates and mocked Bot API metadata."""
import os
import time

import pytest
from playwright.sync_api import expect

from browser_helpers import submit_native
from job_radar.platform import bot, shared_telegram
from job_radar.platform.security import Vault, digest
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_browser import dashboard_server
from test_dashboard import PASSWORD, platform
from test_shared_telegram import SHARED_TOKEN, CUSTOM_TOKEN, _mock_telegram_transport, _start_update

pytestmark = [pytest.mark.browser, pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser check')]


def configured_app(platform, mode='managed'):
    db, key, alice, _ = platform
    app = create_app(db, key)
    token = SHARED_TOKEN if mode == 'managed' else CUSTOM_TOKEN
    app.state.connection_transport = _mock_telegram_transport({token: {'id': 123456789, 'username': 'ReturnTestBot'}}, [])
    if mode == 'managed':
        with Store(db) as store:
            shared_telegram.apply_token_change(store, Vault(key), alice, token,
                {'status': 'valid', 'username': 'ReturnTestBot', 'bot_id': 123456789}, icon_source='default')
    return app


def open_link(page, origin, mode='managed'):
    page.route('**/*', lambda route: route.fallback() if route.request.url.startswith(origin + '/') else route.abort())
    page.goto(origin + '/login')
    page.get_by_label('Email address').fill('alice@example.test')
    page.get_by_label('Password', exact=True).fill(PASSWORD)
    submit_native(page, page.get_by_role('button', name='Sign in', exact=True))
    page.goto(origin + '/connections?section=notifications')
    page.get_by_label('Keep website only', exact=True).uncheck()
    if mode == 'managed':
        submit_native(page, page.get_by_role('button', name='Connect Telegram', exact=True))
    else:
        page.get_by_text('Advanced setup', exact=True).click()
        page.get_by_label('Personal bot token', exact=True).fill(CUSTOM_TOKEN)
        submit_native(page, page.get_by_role('button', name='Save personal bot token', exact=True))
    return page.get_by_role('link', name='Open Telegram and press Start ↗', exact=True).get_attribute('href').split('start=')[1]


def complete_link(platform, code, origin, mode='managed'):
    db, key, *_ = platform
    with Store(db) as store:
        clock = int(time.time())
        vault = Vault(key)
        bot.synchronize(store, bot.enabled_accounts(store, vault), clock)
        bot.accept_update(store, vault, digest(SHARED_TOKEN if mode == 'managed' else CUSTOM_TOKEN),
                          _start_update(100, 1001, code, clock), origin, clock)


@pytest.mark.parametrize('engine,mode,javascript', [
    ('chromium', 'managed', True), ('webkit', 'managed', True),
    ('chromium', 'custom', True), ('chromium', 'managed', False),
])
def test_original_tab_returns_to_notifications_after_start(browser_factory, platform, engine, mode, javascript):
    app = configured_app(platform, mode)
    with dashboard_server(platform, app) as origin:
        page = browser_factory(engine).new_page(viewport={'width': 390, 'height': 844}, java_script_enabled=javascript)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        code = open_link(page, origin, mode)
        linking_url = page.url
        if javascript:
            expect(page.locator('[data-telegram-link-status]')).to_contain_text('Waiting for Start')
        complete_link(platform, code, origin, mode)
        if not javascript:
            assert page.url == linking_url
            expect(page.get_by_text('After pressing Start, return here and select Back to Notifications.', exact=True)).to_be_visible()
            page.get_by_role('link', name='Back to Notifications', exact=True).click()
        expect(page).to_have_url(origin + '/connections?section=notifications#telegram', timeout=10000)
        expect(page.locator('#telegram .tag')).to_have_text('Connected')
        expect(page.get_by_label('Send digests and run alerts', exact=True)).to_be_checked()
        expect(page.get_by_label('Allow bot commands', exact=True)).to_be_checked()
        assert not errors


def test_hidden_link_tab_resumes_after_network_failure_and_stops_after_navigation(browser_factory, platform):
    app = configured_app(platform)
    with dashboard_server(platform, app) as origin:
        page = browser_factory('chromium').new_page()
        failed = []

        def fail_once(route):
            if not failed:
                failed.append(True)
                route.abort()
            else:
                route.continue_()

        page.route('**/connections/telegram/link-status', fail_once)
        code = open_link(page, origin)
        status = page.locator('[data-telegram-link-status]')
        expect(status).to_contain_text('Retrying shortly')
        page.evaluate("""() => {
            Object.defineProperty(document, 'hidden', {configurable: true, value: true});
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        complete_link(platform, code, origin)
        assert '/connections/telegram/link' in page.url
        page.evaluate("""() => {
            Object.defineProperty(document, 'hidden', {configurable: true, value: false});
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        expect(page).to_have_url(origin + '/connections?section=notifications#telegram')
        expect(page.locator('#telegram .tag')).to_have_text('Connected')
        page.locator('#telegram summary').click()
        submit_native(page, page.get_by_role('button', name='Link a different chat', exact=True))
        expect(status).to_contain_text('Waiting for Start')
        # Hold a late completion response while navigating through the enhanced workspace.
        page.evaluate("""() => {
            const originalFetch = window.fetch;
            window.fetch = (...args) => String(args[0]).endsWith('/telegram/link-status')
                ? new Promise(resolve => {
                    document.querySelector('[data-telegram-link]').setAttribute('data-test-check-held', '');
                    window.releaseLinkCheck = () => resolve(new Response(JSON.stringify({
                    owner: document.body.dataset.workspaceUser, status: 'connected'
                }), {headers: {'content-type': 'application/json'}})); })
                : originalFetch(...args);
            window.dispatchEvent(new Event('focus'));
        }""")
        expect(page.locator('[data-test-check-held]')).to_be_attached()
        page.locator('#main-navigation a[href="/overview"]').click()
        expect(page.get_by_role('heading', name='Your overview.', exact=True)).to_be_visible()
        page.evaluate('window.releaseLinkCheck()')
        expect(page).to_have_url(origin + '/overview')


@pytest.mark.parametrize('outcome', ['expired', 'conflict', 'cancelled', 'session', 'owner'])
def test_link_page_stops_without_redirect_on_terminal_status(browser_factory, platform, outcome):
    app = configured_app(platform)
    db, _, alice, _ = platform
    with dashboard_server(platform, app) as origin:
        page = browser_factory('chromium').new_page()
        open_link(page, origin)
        status = page.locator('[data-telegram-link-status]')
        expect(status).to_contain_text('Waiting for Start')
        if outcome == 'session':
            page.context.clear_cookies()
        elif outcome == 'owner':
            page.route('**/connections/telegram/link-status', lambda route: route.fulfill(
                json={'owner': 'another-owner', 'status': 'connected'}))
        else:
            with Store(db) as store, store.transaction():
                if outcome == 'expired':
                    store.db.execute('UPDATE telegram_links SET expires_at=? WHERE user_id=?', (time.time() - 1, alice))
                elif outcome == 'conflict':
                    store.db.execute("UPDATE telegram_links SET error='chat_already_linked' WHERE user_id=?", (alice,))
                else:
                    store.db.execute('DELETE FROM telegram_links WHERE user_id=?', (alice,))
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expected = {'expired': 'expired', 'conflict': 'linked to another', 'cancelled': 'no longer active',
                    'session': 'Sign in again', 'owner': 'account changed'}[outcome]
        expect(status).to_contain_text(expected)
        assert page.url == origin + '/connections/telegram/link'
        assert page.get_by_role('link', name='Back to Notifications', exact=True).is_visible()
