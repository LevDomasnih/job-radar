"""Remote MCP authorization server: DCR, consent, PKCE codes, rotating tokens and revocation (ADR 0133)."""
import base64
import hashlib
import secrets
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from job_radar.platform import mcp_oauth
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.navigation import destination
from job_radar.web.rate_limit import RequestRateLimiter
from test_dashboard import platform, sign_in  # noqa: F401  (fixture)

ORIGIN = 'https://testserver'
RESOURCE = ORIGIN + '/mcp'
REDIRECT = 'http://127.0.0.1:33418/callback'


@pytest.fixture
def remote(platform, monkeypatch):  # noqa: F811
    monkeypatch.setenv('JOB_RADAR_REMOTE_MCP', 'true')
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN', ORIGIN)
    db, key, alice, bob = platform
    with TestClient(create_app(db, key, secure_cookies=True), base_url=ORIGIN) as client:
        yield client, db, key, alice, bob


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    return verifier, challenge


def register(client, **extra):
    body = {'redirect_uris': [REDIRECT], 'client_name': 'Test Assistant', 'token_endpoint_auth_method': 'none',
            'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code']} | extra
    return client.post('/oauth/register', json=body)


def authorize(client, client_id, challenge, scope='read write run', resource=RESOURCE, state='s1'):
    params = {'response_type': 'code', 'client_id': client_id, 'redirect_uri': REDIRECT, 'code_challenge': challenge,
              'code_challenge_method': 'S256', 'state': state, 'scope': scope, 'resource': resource}
    return client.get('/oauth/authorize', params=params, follow_redirects=False)


def consent_token(response):
    location = response.headers['location']
    assert location.startswith(ORIGIN + '/oauth/consent?request=')
    return parse_qs(urlsplit(location).query)['request'][0]


def csrf(client):
    with Store(client.app.state.db_path) as store:
        return store.session(client.cookies['jr_session'])['csrf']


def connect(client, *, scope='read write run', grant=()):
    client_id = register(client).json()['client_id']
    verifier, challenge = pkce()
    token = consent_token(authorize(client, client_id, challenge, scope=scope))
    form = {'csrf': csrf(client), 'request': token, 'decision': 'approve'} | {'scope_' + s: 'on' for s in grant}
    approved = client.post('/oauth/consent', data=form, follow_redirects=False)
    assert approved.status_code == 303, approved.text
    query = parse_qs(urlsplit(approved.headers['location']).query)
    assert approved.headers['location'].startswith(REDIRECT) and query['state'] == ['s1']
    issued = client.post('/oauth/token', data={'grant_type': 'authorization_code', 'code': query['code'][0], 'redirect_uri': REDIRECT,
                                               'client_id': client_id, 'code_verifier': verifier})
    assert issued.status_code == 200, issued.text
    return client_id, query['code'][0], verifier, issued.json()


def access(db, token):
    with Store(db) as store:
        return mcp_oauth.load_access(store, token)


def test_startup_requires_https_origin_and_secure_cookies(platform, monkeypatch):  # noqa: F811
    db, key, *_ = platform
    monkeypatch.setenv('JOB_RADAR_REMOTE_MCP', 'true')
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN', 'http://testserver')
    with pytest.raises(ValueError, match='requires an https://'):
        create_app(db, key, secure_cookies=True)
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN', ORIGIN)
    with pytest.raises(ValueError, match='Secure cookies'):
        create_app(db, key, secure_cookies=False)


def test_routes_exist_only_when_enabled_and_keep_signup_register(platform, monkeypatch):  # noqa: F811
    db, key, *_ = platform
    monkeypatch.delenv('JOB_RADAR_REMOTE_MCP', raising=False)
    with TestClient(create_app(db, key)) as client:
        assert client.post('/oauth/register', json={}).status_code in {404, 405}
        assert client.get('/.well-known/oauth-authorization-server/oauth').status_code == 404
        assert client.get('/register').status_code == 200


def test_metadata_is_rooted_under_oauth(remote):
    client = remote[0]
    metadata = client.get('/.well-known/oauth-authorization-server/oauth').json()
    assert metadata['issuer'] == ORIGIN + '/oauth'
    assert {metadata[k] for k in ('authorization_endpoint', 'token_endpoint', 'registration_endpoint', 'revocation_endpoint')} == {
        ORIGIN + '/oauth/' + p for p in ('authorize', 'token', 'register', 'revoke')}
    assert metadata['code_challenge_methods_supported'] == ['S256'] and set(metadata['scopes_supported']) == {'read', 'write', 'run'}
    assert client.get('/register').status_code == 200  # Signup still owns /register.


@pytest.mark.parametrize('uri', ['http://example.com/cb', 'https://example.com/cb#frag', 'https://user:pw@example.com/cb',
                                 'https://10.0.0.1/cb', 'https://169.254.169.254/cb', 'https://localhost/cb', 'ftp://example.com/cb',
                                 'https://[fd00::1]/cb', 'http://192.168.1.5:8080/cb'])
def test_registration_rejects_unsafe_redirect_uris(remote, uri):
    response = register(remote[0], redirect_uris=[uri])
    assert response.status_code == 400 and response.json()['error'] == 'invalid_redirect_uri'


def test_registration_issues_derived_secrets_and_obeys_admin_switch(remote):
    client, db, key, *_ = remote
    public = register(client)
    assert public.status_code == 201 and public.json().get('client_secret') is None
    assert register(client, redirect_uris=['https://assistant.example.com/oauth/callback']).status_code == 201
    confidential = register(client, token_endpoint_auth_method='client_secret_post').json()
    assert confidential['client_secret'] == Vault(key).oauth_client_secret(confidential['client_id'])
    with Store(db) as store:
        stored = store.db.execute('SELECT metadata_json FROM mcp_oauth_clients WHERE client_id=?', (confidential['client_id'],)).fetchone()[0]
        assert confidential['client_secret'] not in stored
        assert mcp_oauth.get_client(store, Vault(key), confidential['client_id']).client_secret == confidential['client_secret']
        assert register(client, client_name='Evil\u202eppa').status_code == 400
        assert register(client, client_name='x' * 101).status_code == 400
        assert register(client, client_name='Line\n  break').json()['client_name'] == 'Line break'
        with store.transaction():
            mcp_oauth.set_registration_open(store, False)
    closed = register(client)
    assert closed.status_code == 400 and 'disabled' in closed.json()['error_description']


def test_full_flow_issues_read_only_tokens_and_codes_are_single_use(remote):
    client, db, key, alice, bob = remote
    client_id = register(client).json()['client_id']
    verifier, challenge = pkce()
    pending = authorize(client, client_id, challenge)
    assert pending.status_code == 302
    token = consent_token(pending)
    assert client.post('/oauth/consent', data={'request': token, 'decision': 'approve'}, follow_redirects=False).status_code == 303
    assert '/login' in client.post('/oauth/consent', data={'request': token, 'decision': 'approve'}, follow_redirects=False).headers['location']
    sign_in(client)
    assert destination('/oauth/consent?request=' + token) == '/oauth/consent?request=' + token
    client_id, code, verifier, tokens = connect(client)
    assert tokens['scope'] == 'read' and tokens['token_type'].lower() == 'bearer' and tokens['expires_in'] == mcp_oauth.ACCESS_TTL
    granted = access(db, tokens['access_token'])
    assert granted.subject == alice and granted.scopes == ['read'] and granted.resource == RESOURCE
    reused = client.post('/oauth/token', data={'grant_type': 'authorization_code', 'code': code, 'redirect_uri': REDIRECT,
                                               'client_id': client_id, 'code_verifier': verifier})
    assert reused.status_code == 400 and reused.json()['error'] == 'invalid_grant'
    with Store(db) as store:
        assert not store.db.execute('SELECT 1 FROM mcp_oauth_tokens WHERE token_hash=?', (tokens['access_token'],)).fetchone()
        assert [g['scopes'] for g in mcp_oauth.grants(store, alice)] == [['read']] and mcp_oauth.grants(store, bob) == []


def test_elevated_scopes_need_both_request_and_checkbox(remote):
    client, db, *_ = remote
    sign_in(client)
    tokens = connect(client, grant=('write', 'run'))[3]
    assert tokens['scope'] == 'read write run'
    assert connect(client, scope='read', grant=('write', 'run'))[3]['scope'] == 'read'
    assert connect(client, grant=('run',))[3]['scope'] == 'read run'


def test_deny_wrong_resource_and_expired_requests(remote):
    client, db, *_ = remote
    sign_in(client)
    client_id = register(client).json()['client_id']
    verifier, challenge = pkce()
    denied = client.post('/oauth/consent', data={'csrf': csrf(client), 'request': consent_token(authorize(client, client_id, challenge)), 'decision': 'deny'}, follow_redirects=False)
    assert parse_qs(urlsplit(denied.headers['location']).query) == {'error': ['access_denied'], 'state': ['s1']}
    wrong = authorize(client, client_id, challenge, resource='https://elsewhere.example/mcp')
    assert 'error=invalid_target' in wrong.headers['location']
    token = consent_token(authorize(client, client_id, challenge))
    with Store(db) as store, store.transaction():
        store.db.execute('UPDATE mcp_oauth_requests SET expires_at=0')
    assert client.post('/oauth/consent', data={'csrf': csrf(client), 'request': token, 'decision': 'approve'}, follow_redirects=False).status_code == 400


def test_refresh_rotates_and_reuse_revokes_the_grant(remote):
    client, db, *_ = remote
    sign_in(client)
    client_id, _, _, first = connect(client)
    rotated = client.post('/oauth/token', data={'grant_type': 'refresh_token', 'refresh_token': first['refresh_token'], 'client_id': client_id})
    assert rotated.status_code == 200 and rotated.json()['refresh_token'] != first['refresh_token']
    assert access(db, rotated.json()['access_token']).scopes == ['read']
    replay = client.post('/oauth/token', data={'grant_type': 'refresh_token', 'refresh_token': first['refresh_token'], 'client_id': client_id})
    assert replay.status_code == 400 and replay.json()['error'] == 'invalid_grant'
    assert access(db, rotated.json()['access_token']) is None and access(db, first['access_token']) is None
    with Store(db) as store:
        assert store.db.execute('SELECT count(*) FROM mcp_oauth_grants').fetchone()[0] == 0


def test_revocation_endpoint_and_account_events_remove_access(remote):
    client, db, key, alice, bob = remote
    sign_in(client)
    client_id, _, _, tokens = connect(client)
    # mcp==2.3.0 requires the client_secret field on /revoke even for public clients.
    assert client.post('/oauth/revoke', data={'token': tokens['refresh_token'], 'client_id': client_id, 'client_secret': ''}).status_code == 200
    assert access(db, tokens['access_token']) is None
    tokens = connect(client)[3]
    with Store(db) as store:
        grant_id = mcp_oauth.grants(store, alice)[0]['id']
    other = client.post(f'/account/connected-apps/{grant_id + 100}/revoke', data={'csrf': csrf(client)}, follow_redirects=False)
    assert other.status_code == 404
    assert client.post(f'/account/connected-apps/{grant_id}/revoke', data={'csrf': csrf(client)}, follow_redirects=False).status_code == 303
    assert access(db, tokens['access_token']) is None
    tokens = connect(client)[3]
    with Store(db) as store, store.transaction():
        store.db.execute("UPDATE users SET approval_status='disabled' WHERE id=?", (alice,))
    assert access(db, tokens['access_token']) is None  # Every use re-checks the account.
    with Store(db) as store, store.transaction():
        store.db.execute("UPDATE users SET approval_status='approved' WHERE id=?", (alice,))
    assert access(db, tokens['access_token']) is not None
    from job_radar.platform import account_deletion
    sign_in(client, 'bob@example.test')
    bob_tokens = connect(client)[3]
    with Store(db) as store:
        account_deletion.request(store, bob)
        assert store.db.execute('SELECT count(*) FROM mcp_oauth_grants WHERE user_id=?', (bob,)).fetchone()[0] == 0
    assert access(db, bob_tokens['access_token']) is None and access(db, tokens['access_token']) is not None


def test_prune_removes_expired_rows_and_unused_clients(remote):
    client, db, key, alice, _ = remote
    sign_in(client)
    tokens = connect(client)[3]
    lonely = register(client).json()['client_id']
    later = time.time() + mcp_oauth.REFRESH_TTL + 10
    with Store(db) as store:
        mcp_oauth.prune(store, later)
        assert store.db.execute('SELECT count(*) FROM mcp_oauth_tokens').fetchone()[0] == 0
        assert not store.db.execute('SELECT 1 FROM mcp_oauth_clients WHERE client_id=?', (lonely,)).fetchone()
        assert len(mcp_oauth.grants(store, alice)) == 1  # Consent survives token expiry.
    assert access(db, tokens['access_token']) is None


def test_oauth_client_endpoints_have_strict_per_ip_limits():
    limiter = RequestRateLimiter(oauth_register_limit=2, oauth_authorize_limit=2, oauth_token_limit=3)
    assert [limiter.check('POST', '/oauth/register', client_ip='1.2.3.4', user_id=None).allowed for _ in range(3)] == [True, True, False]
    assert limiter.check('POST', '/oauth/register', client_ip='5.6.7.8', user_id=None).allowed
    assert [limiter.check('GET', '/oauth/authorize', client_ip='1.2.3.4', user_id=None).allowed for _ in range(3)] == [True, True, False]
    assert [limiter.check('POST', '/oauth/token', client_ip='1.2.3.4', user_id=None).allowed for _ in range(4)] == [True, True, True, False]


@pytest.mark.parametrize('uri,allowed', [
    ('https://claude.ai/api/mcp/auth_callback', True), ('http://localhost:8080/cb', True), ('http://[::1]:9/cb', True),
    ('https://8.8.8.8/cb', True), ('https://127.0.0.1/cb', False), ('http://example.com/cb', False), ('https://a.localhost/cb', False),
    ('https://example.com:99999/cb', False), ('https://example.com:0/cb', False), ('https://intranet/cb', False),
    ('https://a.b;evil.com/cb', False), ('https://a.b,evil.com/cb', False),
    ('https://bad_host.example.com/cb', False), ('https://-bad.example.com/cb', False),
])
def test_redirect_uri_policy(uri, allowed):
    assert mcp_oauth.redirect_uri_allowed(uri) is allowed


def test_redirect_origin_canonicalizes_hosts_and_ports():
    assert mcp_oauth.redirect_origin('https://Assistant.Example.com/cb') == 'https://assistant.example.com'
    assert mcp_oauth.redirect_origin('http://[::1]:9/cb') == 'http://[::1]:9'
    assert mcp_oauth.redirect_origin('http://127.0.0.1:33418/callback') == 'http://127.0.0.1:33418'


def stale_sign_in(db, user_id):
    with Store(db) as store, store.transaction():
        store.db.execute('UPDATE session_devices SET authenticated_at=? WHERE user_id=?', (time.time() - 3600, user_id))


def test_consent_page_escapes_client_and_scopes_csp_to_redirect_origin(remote):
    client, db, key, alice, _ = remote
    client_id = register(client, client_name='<b>Evil</b> Bot', redirect_uris=['https://assistant.example.com/oauth/cb']).json()['client_id']
    verifier, challenge = pkce()
    params = {'response_type': 'code', 'client_id': client_id, 'redirect_uri': 'https://assistant.example.com/oauth/cb',
              'code_challenge': challenge, 'code_challenge_method': 'S256', 'state': 'x', 'scope': 'read write'}
    pending = client.get('/oauth/authorize', params=params, follow_redirects=False)
    path = urlsplit(pending.headers['location'])
    anonymous = client.get(path.path + '?' + path.query, follow_redirects=False)
    assert anonymous.status_code == 303 and anonymous.headers['location'].startswith('/login?next=%2Foauth%2Fconsent')
    sign_in(client)
    page = client.get(path.path + '?' + path.query)
    assert page.status_code == 200
    assert '&lt;b&gt;Evil&lt;/b&gt; Bot' in page.text and '<b>Evil</b>' not in page.text
    assert 'assistant.example.com' in page.text and 'Name not verified' in page.text
    assert 'data-oauth-scope="write"' in page.text and 'data-oauth-scope="run"' not in page.text
    assert "form-action 'self' https://assistant.example.com" in page.headers['content-security-policy']
    assert page.headers['referrer-policy'] == 'same-origin'
    assert pending.headers['referrer-policy'] == 'no-referrer'
    assert "form-action 'self';" in client.get('/account').headers['content-security-policy'] + ';'
    assert client.get('/oauth/consent?request=' + 'x' * 30).status_code == 400


def test_write_and_run_need_recent_sign_in_but_read_does_not(remote):
    client, db, key, alice, _ = remote
    sign_in(client)
    stale_sign_in(db, alice)
    client_id = register(client).json()['client_id']
    _, challenge = pkce()
    token = consent_token(authorize(client, client_id, challenge))
    blocked = client.post('/oauth/consent', data={'csrf': csrf(client), 'request': token, 'decision': 'approve', 'scope_write': 'on'}, follow_redirects=False)
    assert blocked.status_code == 428 and 'name="current_password"' in blocked.text and 'id="oauth-consent"' in blocked.text
    assert 'data-no-dirty' in blocked.text and 'data-oauth-scope="write" checked' in blocked.text and 'data-oauth-scope="run" checked' not in blocked.text
    allowed = client.post('/oauth/consent', data={'csrf': csrf(client), 'request': token, 'decision': 'approve', 'scope_write': 'on',
                                                  'current_password': 'a-long-test-password-only'}, follow_redirects=False)
    assert allowed.status_code == 303 and 'code=' in allowed.headers['location']
    stale_sign_in(db, alice)
    token = consent_token(authorize(client, client_id, challenge))
    read_only = client.post('/oauth/consent', data={'csrf': csrf(client), 'request': token, 'decision': 'approve'}, follow_redirects=False)
    assert read_only.status_code == 303 and 'code=' in read_only.headers['location']


def test_connected_apps_list_admin_switch_and_password_change(remote):
    client, db, key, alice, _ = remote
    sign_in(client)
    account = client.get('/account')
    assert 'id="connected-apps"' in account.text and 'No assistants are connected' in account.text and ORIGIN + '/mcp' in account.text
    tokens = connect(client, grant=('write',))[3]
    listed = client.get('/account').text
    assert 'Test Assistant' in listed and 'Write' in listed and 'Revoke access' in listed and ORIGIN + '/mcp' in listed
    admin = client.get('/admin?view=mcp')
    assert admin.status_code == 200 and 'id="mcp-registration"' in admin.text and 'data-mcp-registration>Open' in admin.text
    assert client.post('/admin/mcp-registration', data={'csrf': csrf(client), 'open': '0'}, follow_redirects=False).status_code == 303
    assert 'data-mcp-registration>Closed' in client.get('/admin?view=mcp').text and register(client).status_code == 400
    assert access(db, tokens['access_token']) is not None  # Closing registration keeps existing connections.
    with Store(db) as store:
        actions = [r[0] for r in store.db.execute('SELECT action FROM admin_operation_events ORDER BY id')]
        assert 'mcp_registration_closed' in actions
    changed = client.post('/account/password', data={'csrf': csrf(client), 'current': 'a-long-test-password-only',
                                                     'password': 'another-long-test-password'}, follow_redirects=False)
    assert changed.status_code == 303
    assert access(db, tokens['access_token']) is None
    with Store(db) as store:
        assert mcp_oauth.grants(store, alice) == []


def test_account_and_admin_hide_remote_mcp_when_disabled(platform, monkeypatch):  # noqa: F811
    db, key, *_ = platform
    monkeypatch.delenv('JOB_RADAR_REMOTE_MCP', raising=False)
    with TestClient(create_app(db, key)) as client:
        sign_in(client)
        assert 'connected-apps' not in client.get('/account').text
        assert 'view=mcp' not in client.get('/admin').text
        assert client.get('/admin?view=mcp').status_code == 404


def test_google_only_consent_reauth_preserves_request_token(platform, monkeypatch):  # noqa: F811
    from urllib.parse import quote
    monkeypatch.setenv('JOB_RADAR_REMOTE_MCP', 'true')
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN', ORIGIN)
    monkeypatch.setenv('GOOGLE_CLIENT_ID', 'test-client.apps.googleusercontent.com')
    monkeypatch.setenv('GOOGLE_CLIENT_SECRET', 'test-client-secret')
    db, key, alice, _ = platform
    with TestClient(create_app(db, key, secure_cookies=True), base_url=ORIGIN) as client:
        sign_in(client)
        with Store(db) as store, store.transaction():
            store.db.execute('UPDATE users SET password_enabled=0 WHERE id=?', (alice,))
            store.db.execute("INSERT INTO google_identities VALUES ('sub-alice',?,'alice@example.test',1)", (alice,))
        stale_sign_in(db, alice)
        client_id = register(client).json()['client_id']
        _, challenge = pkce()
        token = consent_token(authorize(client, client_id, challenge))
        blocked = client.post('/oauth/consent', data={'csrf': csrf(client), 'request': token, 'decision': 'approve', 'scope_write': 'on'}, follow_redirects=False)
        expected_next = quote('/oauth/consent?request=' + token)
        assert blocked.status_code == 428
        assert f'/account/confirm?next={expected_next}' in blocked.text
        confirm = client.get('/account/confirm?next=' + expected_next)
        assert confirm.status_code == 200 and f'value="/oauth/consent?request={token}"' in confirm.text


def test_google_unlink_revokes_mcp_grants_and_exchange_refresh_checks_expiry(remote):
    from mcp.server.auth.provider import TokenError
    client, db, key, alice, _ = remote
    sign_in(client)
    client_id, _, _, tokens = connect(client, grant=('write',))
    with Store(db) as store:
        vault = Vault(key)
        client_info = mcp_oauth.get_client(store, vault, client_id)
        refresh = mcp_oauth.load_refresh(store, client_info, tokens['refresh_token'])
        assert refresh is not None
        with pytest.raises(TokenError):
            mcp_oauth.exchange_refresh(store, client_info, refresh, ['read'], stamp=time.time() + mcp_oauth.REFRESH_TTL + 10)
    with Store(db) as store, store.transaction():
        store.db.execute("INSERT INTO google_identities VALUES ('sub-alice-unlink',?,'alice@example.test',1)", (alice,))
    unlinked = client.post('/account/google/unlink', data={'csrf': csrf(client)}, follow_redirects=False)
    assert unlinked.status_code == 303
    assert access(db, tokens['access_token']) is None
    with Store(db) as store:
        assert mcp_oauth.grants(store, alice) == []


def test_dcr_evicts_stale_ungranted_clients_and_caps_grants_and_requests(remote, monkeypatch):
    client, db, key, alice, _ = remote
    sign_in(client)
    monkeypatch.setattr(mcp_oauth, 'MAX_UNGRANTED_CLIENTS', 2)
    c1 = register(client).json()['client_id']
    c2 = register(client).json()['client_id']
    assert register(client).status_code == 400  # Fresh ungranted clients fill the cap.
    with Store(db) as store, store.transaction():
        store.db.execute('UPDATE mcp_oauth_clients SET created_at=? WHERE client_id=?', (time.time() - mcp_oauth.UNGRANTED_EVICT_AGE - 10, c1))
    assert register(client).status_code == 201  # Stale (>15m) ungranted client is evicted automatically.
    with Store(db) as store:
        assert not store.db.execute('SELECT 1 FROM mcp_oauth_clients WHERE client_id=?', (c1,)).fetchone()
        assert store.db.execute('SELECT 1 FROM mcp_oauth_clients WHERE client_id=?', (c2,)).fetchone()
    _, challenge = pkce()
    assert 'error=invalid_request' in authorize(client, c2, challenge, state='s' * (mcp_oauth.MAX_STATE_LENGTH + 1)).headers['location']
    assert 'error=invalid_request' in authorize(client, c2, 'short').headers['location']
    monkeypatch.setattr(mcp_oauth, 'MAX_UNGRANTED_CLIENTS', 100)
    monkeypatch.setattr(mcp_oauth, 'MAX_GRANTS_PER_USER', 1)
    connect(client)
    c3 = register(client).json()['client_id']
    tok = consent_token(authorize(client, c3, challenge))
    blocked = client.post('/oauth/consent', data={'csrf': csrf(client), 'request': tok, 'decision': 'approve'}, follow_redirects=False)
    assert blocked.status_code == 400 and 'at most 1' in blocked.text


def test_env_defaults_and_admin_mcp_config_save_reset_and_audit(platform, monkeypatch):  # noqa: F811
    monkeypatch.setenv('JOB_RADAR_REMOTE_MCP', 'true')
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN', ORIGIN)
    monkeypatch.setenv('JOB_RADAR_MCP_REGISTRATION_OPEN', 'false')
    monkeypatch.setenv('JOB_RADAR_MCP_MAX_CONCURRENT', '999')  # Clamped to 32.
    monkeypatch.setenv('JOB_RADAR_MCP_MAX_PER_USER', '5')
    monkeypatch.setenv('JOB_RADAR_MCP_GRANT_RPM', '80')
    monkeypatch.setenv('JOB_RADAR_MCP_WRITES_PER_10M', 'bad')  # Falls back to 30.
    db, key, alice, bob = platform
    with TestClient(create_app(db, key, secure_cookies=True), base_url=ORIGIN) as client:
        assert client.app.state.mcp_config.registration_open is False
        assert client.app.state.mcp_config.max_concurrent == 32
        assert client.app.state.mcp_config.max_per_user == 5
        assert client.app.state.mcp_config.grant_rpm == 80
        assert client.app.state.mcp_config.writes_per_10m == 30
        assert client.app.state.rate_limiter.mcp_token_limit == 80
        assert client.app.state.mcp_queue.max_concurrent == 32
        # Non-admin cannot view or edit /admin?view=mcp.
        sign_in(client, 'bob@example.test')
        assert client.get('/admin?view=mcp').status_code == 403
        assert client.post('/admin/mcp/config', data={'csrf': csrf(client), 'endpoint_mode': 'paused'}).status_code == 403
        sign_in(client, 'alice@example.test')
        # Invalid config rejected cleanly with 400.
        bad = client.post('/admin/mcp/config', data={'csrf': csrf(client), 'max_concurrent': '2', 'max_per_user': '4'})
        assert bad.status_code == 400
        # Stale sign-in requires recent auth (428).
        stale_sign_in(db, alice)
        assert client.post('/admin/mcp/config', data={'csrf': csrf(client), 'endpoint_mode': 'read_only'}).status_code == 428
        # Valid override applies live and writes audit entry.
        saved = client.post('/admin/mcp/config', data={
            'csrf': csrf(client), 'current_password': 'a-long-test-password-only',
            'endpoint_mode': 'read_only', 'open': '1',
            'max_concurrent': '6', 'max_per_user': '2', 'grant_rpm': '50', 'user_rpm': '90',
            'ip_rpm': '1000', 'global_rpm': '1500', 'writes_per_10m': '15', 'max_grants_per_user': '10',
        }, follow_redirects=False)
        assert saved.status_code == 303 and saved.headers['location'] == '/admin?view=mcp&saved=1'
        assert client.app.state.mcp_config.endpoint_mode == 'read_only'
        assert client.app.state.mcp_config.registration_open is True
        assert client.app.state.mcp_queue.max_concurrent == 6 and client.app.state.mcp_queue.max_per_user == 2
        assert client.app.state.rate_limiter.mcp_token_limit == 50 and client.app.state.rate_limiter.mcp_global_limit == 1500
        # Reset restores .env defaults cleanly.
        reset = client.post('/admin/mcp/config', data={'csrf': csrf(client), 'action': 'reset'}, follow_redirects=False)
        assert reset.status_code == 303 and reset.headers['location'] == '/admin?view=mcp&reset=1'
        assert client.app.state.mcp_config.endpoint_mode == 'active'
        assert client.app.state.mcp_config.registration_open is False
        assert client.app.state.mcp_config.max_concurrent == 32 and client.app.state.rate_limiter.mcp_token_limit == 80
        with Store(db) as store:
            actions = [r[0] for r in store.db.execute('SELECT action FROM admin_operation_events ORDER BY id')]
            assert 'mcp_config_updated' in actions and 'mcp_config_reset' in actions
