"""Offline browser verification for remote MCP consent, Connected apps, and Admin Remote MCP UI."""
import datetime
import ipaddress
import os
import socket
import threading
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

import pytest
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from job_radar.platform import mcp_oauth
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from browser_helpers import submit_native
from test_dashboard import PASSWORD, platform  # noqa: F401
from test_mcp_oauth import pkce


def _loopback_cert(directory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, '127.0.0.1')])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.IPv4Address('127.0.0.1'))]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_path = directory / 'cert.pem'
    key_path = directory / 'key.pem'
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    return str(cert_path), str(key_path)


@contextmanager
def remote_mcp_server(platform_fixture, tmp_path, monkeypatch):
    db, key, *_ = platform_fixture
    cert_path, key_path = _loopback_cert(tmp_path)
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    sock.listen(16)
    port = sock.getsockname()[1]
    origin = f'https://127.0.0.1:{port}'
    monkeypatch.setenv('JOB_RADAR_REMOTE_MCP', 'true')
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN', origin)
    app = create_app(db, key, secure_cookies=True)
    server = uvicorn.Server(uvicorn.Config(
        app, host='127.0.0.1', port=port, log_level='error', lifespan='on',
        ssl_certfile=cert_path, ssl_keyfile=key_path,
    ))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.025)
        assert server.started
        yield origin, app
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


@pytest.mark.browser
@pytest.mark.skipif(os.getenv('RUN_BROWSER') != '1', reason='Explicit offline browser check')
def test_remote_mcp_consent_connected_apps_and_admin_ui(browser_factory, platform, tmp_path, monkeypatch):  # noqa: F811
    from playwright.sync_api import expect
    db, key, alice, _ = platform
    with remote_mcp_server(platform, tmp_path, monkeypatch) as (origin, app):
        browser = browser_factory('chromium')
        context = browser.new_context(viewport={'width': 375, 'height': 900}, ignore_https_errors=True)
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
        page = context.new_page()
        page_errors = []
        page.on('pageerror', lambda err: page_errors.append(str(err)))
        page.on('dialog', lambda dialog: dialog.accept())

        page.goto(origin + '/login')
        page.get_by_label('Email address').fill('alice@example.test')
        page.get_by_label('Password', exact=True).fill(PASSWORD)
        submit_native(page, page.get_by_role('button', name='Sign in', exact=True))
        expect(page).to_have_url(origin + '/overview')

        # Register a client and create a pending authorization request.
        reg = page.request.post(origin + '/oauth/register', data={
            'redirect_uris': ['http://127.0.0.1:33418/callback'],
            'client_name': 'Browser Test Assistant',
            'token_endpoint_auth_method': 'none',
            'grant_types': ['authorization_code', 'refresh_token'],
            'response_types': ['code'],
        })
        assert reg.status == 201
        client_id = reg.json()['client_id']
        _, challenge = pkce()
        auth = page.request.get(
            origin + '/oauth/authorize',
            params={
                'response_type': 'code', 'client_id': client_id,
                'redirect_uri': 'http://127.0.0.1:33418/callback',
                'code_challenge': challenge, 'code_challenge_method': 'S256',
                'state': 'b1', 'scope': 'read write run', 'resource': origin + '/mcp',
            },
            max_redirects=0,
        )
        assert auth.status == 302
        consent_path = urlsplit(auth.headers['location'])
        consent_url = origin + consent_path.path + '?' + consent_path.query

        # Open /oauth/consent at 375px and verify 200% reflow + data-no-dirty prevents auto-approval dialog.
        page.goto(consent_url)
        expect(page.get_by_role('heading', name='Connect an assistant?')).to_be_visible()
        for scale in ('100%', '200%'):
            page.evaluate('v=>document.documentElement.style.fontSize=v', scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), ('oauth_consent', scale)
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.locator('[data-oauth-scope="write"]').check()
        # Clicking the Connected apps link must navigate cleanly without popping up #unsaved-dialog.
        page.get_by_role('link', name='Account → Connected apps').click()
        expect(page).to_have_url(origin + '/account#connected-apps')
        assert page.evaluate('!document.getElementById("unsaved-dialog")?.open')
        with Store(db) as store:
            assert mcp_oauth.grants(store, alice) == []  # Never silently approved on navigation!

        # Return to consent with stale sign-in: submitting Write shows 428 and preserves checked Write box.
        with Store(db) as store, store.transaction():
            store.db.execute('UPDATE session_devices SET authenticated_at=? WHERE user_id=?', (time.time() - 3600, alice))
        page.goto(consent_url)
        page.locator('[data-oauth-scope="write"]').check()
        submit_native(page, page.get_by_role('button', name='Allow', exact=True))
        expect(page.locator('input[name="current_password"]')).to_be_visible()
        expect(page.locator('[data-oauth-scope="write"]')).to_be_checked()
        expect(page.locator('[data-oauth-scope="run"]')).not_to_be_checked()

        # Approve with password confirmation, then verify Connected apps + Admin Remote MCP tab at 375px.
        page.locator('input[name="current_password"]').fill(PASSWORD)
        page.route('http://127.0.0.1:33418/**', lambda route: route.fulfill(status=200, body='ok'))
        submit_native(page, page.get_by_role('button', name='Allow', exact=True))
        with Store(db) as store:
            grants = mcp_oauth.grants(store, alice)
            assert len(grants) == 1 and grants[0]['scopes'] == ['read', 'write']
            with store.transaction():
                mcp_oauth.record_event(store, grants[0]['id'], 'set_decision', 'job:1', 'ok')

        page.goto(origin + '/account#connected-apps')
        expect(page.get_by_text('Browser Test Assistant')).to_be_visible()
        expect(page.get_by_text(origin + '/mcp')).to_be_visible()
        page.locator('#connected-apps summary').click()
        expect(page.get_by_role('link', name='job #1')).to_be_visible()

        page.goto(origin + '/admin?view=mcp')
        expect(page.get_by_role('heading', name='Remote MCP.')).to_be_visible()
        for scale in ('100%', '200%'):
            page.evaluate('v=>document.documentElement.style.fontSize=v', scale)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), ('admin_mcp', scale)
        page.evaluate('document.documentElement.style.fontSize="100%"')
        page.get_by_label('HTTP req/min per grant (10–600)').fill('90')
        submit_native(page, page.get_by_role('button', name='Save limits', exact=True))
        expect(page.get_by_text('Remote MCP settings saved and applied live.')).to_be_visible()
        assert app.state.mcp_config.grant_rpm == 90
        assert not page_errors
        context.close()
