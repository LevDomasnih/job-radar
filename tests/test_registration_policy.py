import json
import httpx
from fastapi.testclient import TestClient

from job_radar.platform import accounts, account_deletion, admin_notifications, email_verification as verification, sessions
from job_radar.platform.security import Vault, password_hash
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import PASSWORD, platform, sign_in


def latest_verification_token(db, key, email):
    with Store(db) as store:
        row = store.db.execute(
            "SELECT v.token_ciphertext FROM email_verifications v JOIN users u ON u.id=v.user_id WHERE u.email=? ORDER BY v.requested_at DESC LIMIT 1",
            (email,),
        ).fetchone()
    return json.loads(Vault(key).fernet.decrypt(row[0].encode()).decode())[3]


def test_env_default_fails_closed_and_dashboard_overrides(platform, monkeypatch):
    db, key, alice, bob = platform
    monkeypatch.delenv('JOB_RADAR_REQUIRE_ADMIN_APPROVAL', raising=False)
    with Store(db) as store:
        assert accounts.require_admin_approval(store) is True
        assert accounts.registration_policy(store) == {'required': True, 'source': 'env', 'env_default': True}
    monkeypatch.setenv('JOB_RADAR_REQUIRE_ADMIN_APPROVAL', 'unexpected-value')
    with Store(db) as store:
        assert accounts.require_admin_approval(store) is True
    monkeypatch.setenv('JOB_RADAR_REQUIRE_ADMIN_APPROVAL', 'false')
    with Store(db) as store:
        assert accounts.require_admin_approval(store) is False
        assert accounts.registration_policy(store) == {'required': False, 'source': 'env', 'env_default': False}

    with TestClient(create_app(db, key)) as client:
        # Non-admin cannot change registration policy.
        bob_csrf = sign_in(client, 'bob@example.test')
        assert client.post('/admin/registration-policy', data={'csrf': bob_csrf, 'require_admin_approval': 'true'}).status_code == 403

    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        assert 'Automatic approval' in client.get('/admin').text
        # CSRF + origin + recent auth enforced.
        assert client.post('/admin/registration-policy', data={'csrf': 'wrong', 'require_admin_approval': 'true'}).status_code == 403
        assert client.post('/admin/registration-policy', data={'csrf': csrf, 'require_admin_approval': 'true'}, headers={'Origin': 'https://evil.test'}).status_code == 403
        with Store(db) as store, store.transaction():
            store.db.execute("UPDATE session_devices SET authenticated_at=0 WHERE user_id=?", (alice,))
        assert client.post('/admin/registration-policy', data={'csrf': csrf, 'require_admin_approval': 'true'}).status_code == 428
        res = client.post('/admin/registration-policy', data={'csrf': csrf, 'require_admin_approval': 'true', 'current_password': PASSWORD}, follow_redirects=False)
        assert res.status_code == 303 and res.headers['location'] == '/admin?view=pending&saved=1'

    with Store(db) as store:
        assert accounts.require_admin_approval(store) is True
        assert accounts.registration_policy(store) == {'required': True, 'source': 'dashboard', 'env_default': False}


def test_auto_approve_email_and_google_registrations_without_enabling_disabled(platform, monkeypatch):
    db, key, alice, _ = platform
    monkeypatch.setenv('JOB_RADAR_REQUIRE_ADMIN_APPROVAL', 'false')

    with TestClient(create_app(db, key)) as client:
        register_page = client.get('/register').text
        assert 'Verify your email and set a password to start using Job Radar.' in register_page
        assert 'wait for admin approval' not in register_page.lower()
        csrf = client.cookies['jr_login_csrf']
        assert client.post('/register', data={'csrf': csrf, 'email': 'newuser@example.test'}).status_code == 200
        token = latest_verification_token(db, key, 'newuser@example.test')
        verify = client.get('/verify-email?token=' + token, follow_redirects=False)
        assert verify.status_code == 303 and verify.headers['location'] == '/register/complete'
        complete_page = client.get('/register/complete')
        assert complete_page.status_code == 200
        complete_csrf = client.cookies['jr_login_csrf']
        done = client.post(
            '/register/complete',
            data={'csrf': complete_csrf, 'password': PASSWORD, 'password_confirmation': PASSWORD},
            follow_redirects=False,
        )
        assert done.status_code == 303 and done.headers['location'] == '/how-it-works'
        assert 'jr_session' in client.cookies

    with Store(db) as store:
        row = store.db.execute("SELECT active, approval_status, email_verified_at FROM users WHERE email='newuser@example.test'").fetchone()
        assert row['active'] == 1 and row['approval_status'] == 'approved' and row['email_verified_at']

        # Authoritative Google signup activates immediately when approval is disabled.
        uid, active = accounts.google_signin(store, {'email': 'guser@example.test', 'sub': 'sub-auto-1', 'authoritative': True})
        assert active is True
        grow = store.db.execute('SELECT active, approval_status FROM users WHERE id=?', (uid,)).fetchone()
        assert grow['active'] == 1 and grow['approval_status'] == 'approved'

        # Disabled account is NEVER auto-enabled during Google sign-in.
        disabled_uid = accounts.create(store, 'blocked@example.test', password_hash(PASSWORD), password_enabled=True, approved=False, verified=True)
        with store.transaction():
            store.db.execute("UPDATE users SET active=0, approval_status='disabled' WHERE id=?", (disabled_uid,))
        try:
            accounts.google_signin(store, {'email': 'blocked@example.test', 'sub': 'sub-blocked', 'authoritative': True})
            raise AssertionError('Expected disabled account to stay rejected')
        except ValueError as exc:
            assert 'disabled' in str(exc).lower()


def test_approve_all_pending_approves_only_verified_waitlist(platform):
    db, key, alice, _ = platform
    vault = Vault(key)
    with Store(db) as store:
        # 2 verified pending registrations
        for addr in ('wait1@example.test', 'wait2@example.test'):
            verification.request(store, vault, addr)
            tok = latest_verification_token(db, key, addr)
            verification.complete(store, tok, password_hash(PASSWORD))
        # 1 unverified registration (must stay pending/unverified)
        verification.request(store, vault, 'unverified@example.test')
        # 1 disabled verified registration (must stay disabled)
        with store.transaction():
            dis = accounts.create(store, 'disabled@example.test', password_hash(PASSWORD), password_enabled=True, approved=False, verified=True)
            store.db.execute("UPDATE users SET approval_status='disabled', active=0 WHERE id=?", (dis,))

    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        page = client.get('/admin?view=pending').text
        assert 'Approve all pending (2)' in page
        res = client.post('/admin/approve-all-pending', data={'csrf': csrf}, follow_redirects=False)
        assert res.status_code == 303 and res.headers['location'] == '/admin?view=pending&saved=1'

    with Store(db) as store:
        statuses = {r['email']: (r['active'], r['approval_status']) for r in store.db.execute('SELECT email, active, approval_status FROM users')}
        assert statuses['wait1@example.test'] == (1, 'approved')
        assert statuses['wait2@example.test'] == (1, 'approved')
        assert statuses['unverified@example.test'] == (0, 'pending')
        assert statuses['disabled@example.test'] == (0, 'disabled')
        queued = {r[0] for r in store.db.execute("SELECT recipient FROM approval_emails WHERE status='queued'")}
        assert {'wait1@example.test', 'wait2@example.test'} <= queued


def test_admin_telegram_pending_approval_notifications_opt_in_default_and_lifecycle(platform, monkeypatch):
    db, key, alice, bob = platform
    vault = Vault(key)
    monkeypatch.setenv('JOB_RADAR_PUBLIC_ORIGIN', 'https://jobs.example.test')

    # Connect Telegram for admin alice (default: admin_pending_approval_telegram=True).
    with Store(db) as store:
        settings = store.settings(alice)
        assert settings.admin_pending_approval_telegram is True
        settings.telegram_chat = '999888'
        store.save_settings(alice, settings)
        store.save_secret(alice, 'telegram', '123456:TEST-ADMIN-BOT-TOKEN', vault)

        # Unverified signup must NOT queue an admin notification.
        verification.request(store, vault, 'pending1@example.test')
        assert store.db.execute('SELECT count(*) FROM admin_pending_notifications').fetchone()[0] == 0

        # Completing email verification queues one alert for alice.
        tok = latest_verification_token(db, key, 'pending1@example.test')
        uid1 = verification.complete(store, tok, password_hash(PASSWORD))
        assert store.db.execute("SELECT count(*) FROM admin_pending_notifications WHERE user_id=? AND applicant_id=? AND status='queued'", (alice, uid1)).fetchone()[0] == 1

        # Authoritative Google signup entering pending also queues an alert.
        uid2, active2 = accounts.google_signin(store, {'email': 'pending2@example.test', 'sub': 'sub-pending-2', 'authoritative': True})
        assert active2 is False
        assert store.db.execute("SELECT count(*) FROM admin_pending_notifications WHERE user_id=? AND applicant_id=? AND status='queued'", (alice, uid2)).fetchone()[0] == 1

    # Deliver first queued notification through mock Telegram transport.
    sent_payloads = []
    def transport(request):
        assert request.url == httpx.URL('https://api.telegram.org/bot123456:TEST-ADMIN-BOT-TOKEN/sendMessage')
        sent_payloads.append(json.loads(request.content.decode()))
        return httpx.Response(200, json={'ok': True, 'result': {'message_id': 77}})

    with Store(db) as store, httpx.Client(transport=httpx.MockTransport(transport)) as http:
        assert admin_notifications.process_one(store, vault, client=http) is True
        assert len(sent_payloads) == 1
        body = sent_payloads[0]
        assert body['chat_id'] == '999888'
        assert '<b>Pending approval (2)</b>' in body['text']
        assert 'pending1@example.test' in body['text'] and 'pending2@example.test' in body['text']
        assert 'verified their email' not in body['text'] and 'Password' not in body['text']
        assert body['reply_markup']['inline_keyboard'][0][0]['url'] == 'https://jobs.example.test/admin?view=pending'
        assert store.db.execute('SELECT status FROM admin_pending_notifications WHERE applicant_id=?', (uid1,)).fetchone()[0] == 'sent'

        # If second applicant is approved before worker sends, worker cancels silently without sending.
        with store.transaction():
            store.db.execute("UPDATE users SET active=1, approval_status='approved' WHERE id=?", (uid2,))
        assert admin_notifications.process_one(store, vault, client=http) is True
        assert len(sent_payloads) == 1
        assert store.db.execute('SELECT status FROM admin_pending_notifications WHERE applicant_id=?', (uid2,)).fetchone()[0] == 'cancelled'

    # Non-admin cannot toggle admin notification preference; admin can opt out via /admin/notifications.
    with TestClient(create_app(db, key)) as client:
        bob_csrf = sign_in(client, 'bob@example.test')
        assert client.post('/admin/notifications', data={'csrf': bob_csrf}).status_code == 403

    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        assert 'Notify me on Telegram when a verified registration awaits approval' in client.get('/admin').text
        # Queue another pending signup, then opt out — queued alert gets cancelled and future ones aren't queued.
        with Store(db) as store:
            uid3, _ = accounts.google_signin(store, {'email': 'pending3@example.test', 'sub': 'sub-pending-3', 'authoritative': True})
            assert store.db.execute("SELECT status FROM admin_pending_notifications WHERE applicant_id=?", (uid3,)).fetchone()[0] == 'queued'
        res = client.post('/admin/notifications', data={'csrf': csrf}, follow_redirects=False)
        assert res.status_code == 303 and res.headers['location'] == '/admin?view=pending&saved=1'

    with Store(db) as store:
        assert store.settings(alice).admin_pending_approval_telegram is False
        assert store.db.execute('SELECT status FROM admin_pending_notifications WHERE applicant_id=?', (uid3,)).fetchone()[0] == 'cancelled'
        uid4, _ = accounts.google_signin(store, {'email': 'pending4@example.test', 'sub': 'sub-pending-4', 'authoritative': True})
        assert store.db.execute('SELECT count(*) FROM admin_pending_notifications WHERE applicant_id=?', (uid4,)).fetchone()[0] == 0

        # Restart recovery marks in-flight sends uncertain; applicant purge cleans up rows cleanly.
        with store.transaction():
            store.db.execute("UPDATE admin_pending_notifications SET status='sending' WHERE applicant_id=?", (uid1,))
        admin_notifications.recover(store)
        assert store.db.execute('SELECT status FROM admin_pending_notifications WHERE applicant_id=?', (uid1,)).fetchone()[0] == 'uncertain'

        # Deleting an applicant (once approved/active) purges their admin_pending_notifications row cleanly.
        account_deletion.request(store, uid2)
        assert account_deletion.purge_one(store) is True
        assert store.db.execute('SELECT count(*) FROM admin_pending_notifications WHERE applicant_id=?', (uid2,)).fetchone()[0] == 0

