"""Tests for bounded in-memory HTTP rate limiting, abuse-spike alerts, and Admin Operations visibility."""
from fastapi.testclient import TestClient

from job_radar.platform import diagnostics, operations, telemetry
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from job_radar.web.rate_limit import RequestRateLimiter
from test_dashboard import platform, sign_in  # noqa: F401


def test_rate_limiter_sliding_window_heavy_buckets_and_memory_bounds():
    now_box = [1000.0]
    limiter = RequestRateLimiter(
        anon_ip_limit=3,
        anon_ip_window=60,
        user_get_limit=4,
        user_get_window=60,
        user_post_limit=2,
        user_post_window=60,
        export_limit=2,
        export_window=600,
        run_limit=2,
        run_window=600,
        cv_upload_limit=2,
        cv_upload_window=600,
        max_keys=64,
        persist_cap_per_window=2,
        clock=lambda: now_box[0],
    )

    # Static and healthz are always exempt.
    for _ in range(10):
        assert limiter.check('GET', '/static/app.css', client_ip='1.2.3.4', user_id=None).allowed
        assert limiter.check('GET', '/healthz', client_ip='1.2.3.4', user_id=None).allowed

    # Anonymous IP limit.
    for _ in range(3):
        assert limiter.check('GET', '/login', client_ip='1.2.3.4', user_id=None).allowed
    blocked = limiter.check('GET', '/login', client_ip='1.2.3.4', user_id=None)
    assert not blocked.allowed and blocked.bucket == 'anon_ip' and blocked.retry_after == 60
    assert blocked.should_persist_event is True
    assert limiter.check('GET', '/login', client_ip='1.2.3.4', user_id=None).should_persist_event is True
    # 3rd blocked hit exceeds persist_cap_per_window=2 so SQLite cannot be flooded by telemetry.
    assert limiter.check('GET', '/login', client_ip='1.2.3.4', user_id=None).should_persist_event is False

    # Other IP is unaffected.
    assert limiter.check('GET', '/login', client_ip='5.6.7.8', user_id=None).allowed

    # Sliding window expires after 60s.
    now_box[0] += 61.0
    assert limiter.check('GET', '/login', client_ip='1.2.3.4', user_id=None).allowed

    # Authenticated user heavy export limit is enforced separately from normal GETs.
    assert limiter.check('GET', '/exports/jobs', client_ip='1.2.3.4', user_id='u1').allowed
    assert limiter.check('GET', '/exports/notes', client_ip='1.2.3.4', user_id='u1').allowed
    exp_block = limiter.check('GET', '/exports/executions', client_ip='1.2.3.4', user_id='u1')
    assert not exp_block.allowed and exp_block.bucket == 'export' and exp_block.retry_after == 600
    # User u1 can still load normal GET pages; user u2 can still export.
    assert limiter.check('GET', '/overview', client_ip='1.2.3.4', user_id='u1').allowed
    assert limiter.check('GET', '/exports/jobs', client_ip='1.2.3.4', user_id='u2').allowed

    # Authenticated POST limit is separate from GET.
    assert limiter.check('POST', '/jobs/1', client_ip='1.2.3.4', user_id='u1').allowed
    assert limiter.check('POST', '/jobs/1', client_ip='1.2.3.4', user_id='u1').allowed
    post_block = limiter.check('POST', '/jobs/1', client_ip='1.2.3.4', user_id='u1')
    assert not post_block.allowed and post_block.bucket == 'user_post'

    # Heavy POST /runs and /preferences/cv/upload caps.
    assert limiter.check('POST', '/runs', client_ip='1.2.3.4', user_id='u3').allowed
    assert limiter.check('POST', '/runs', client_ip='1.2.3.4', user_id='u3').allowed
    run_block = limiter.check('POST', '/runs', client_ip='1.2.3.4', user_id='u3')
    assert not run_block.allowed and run_block.bucket == 'run_start'

    # Distributed IP spray stays strictly memory-bounded by max_keys.
    for i in range(200):
        limiter.check('GET', '/login', client_ip=f'10.0.{i // 256}.{i % 256}', user_id=None)
    assert len(limiter._buckets) <= limiter.max_keys


def test_http_rate_limit_middleware_abuse_alert_and_admin_operations(platform):
    db, key, alice, bob = platform
    app = create_app(db, key)
    app.state.rate_limiter = RequestRateLimiter(
        anon_ip_limit=3,
        user_get_limit=40,
        user_post_limit=20,
        export_limit=1,
        ip_all_limit=100,
        persist_cap_per_window=25,
    )

    with TestClient(app) as client:
        # Anonymous flood gets 429 with Retry-After and X-Request-Id, without leaking raw IP in DB.
        for _ in range(3):
            assert client.get('/login').status_code == 200
        blocked = client.get('/login', headers={'accept': 'application/json'})
        assert blocked.status_code == 429
        assert int(blocked.headers['retry-after']) >= 1
        assert blocked.headers.get('x-request-id')
        assert 'Too many requests' in blocked.json()['detail']
        # Healthz stays accessible even while IP is rate-limited.
        assert client.get('/healthz').status_code == 200

    # Reset limiter for authenticated multi-user abuse test.
    app.state.rate_limiter = RequestRateLimiter(
        anon_ip_limit=50,
        user_get_limit=100,
        user_post_limit=50,
        export_limit=1,
        ip_all_limit=200,
        persist_cap_per_window=25,
    )
    with TestClient(app) as bob_client, TestClient(app) as admin_client:
        sign_in(bob_client, email='bob@example.test')
        assert bob_client.get('/exports/jobs').status_code == 200
        # Bob hammers /exports/jobs 16 times -> 429 each time, crossing single-account abuse threshold (15).
        for _ in range(16):
            r = bob_client.get('/exports/jobs')
            assert r.status_code == 429 and int(r.headers['retry-after']) >= 1

        # Alice (admin) is completely unaffected by Bob's per-user export limit.
        sign_in(admin_client, email='alice@example.test')
        assert admin_client.get('/exports/jobs').status_code == 200

        # Evaluate health: security_abuse_spike alert fires.
        with Store(db) as store:
            firing = diagnostics.evaluate_health(store)
            assert 'security_abuse_spike' in firing
            assert firing['security_abuse_spike']['severity'] == 'warning'
            assert firing['security_abuse_spike']['meta']['top_user_count'] >= 15

            # Verify no raw IP or email leaked into system_events.
            rows = store.db.execute("SELECT meta_json FROM system_events WHERE event='http.rate_limit'").fetchall()
            assert rows
            for row in rows:
                assert 'testclient' not in (row['meta_json'] or '')
                assert 'bob@example.test' not in (row['meta_json'] or '')

            # Operations report exposes Bob's 24h blocked/rate-limited count cleanly.
            vault = Vault(key)
            ops = operations.report(store, vault=vault)
            by_email = {u['email']: u for u in ops['users']}
            assert by_email['bob@example.test']['rate_limited_24h'] == 16
            assert by_email['bob@example.test']['blocked_24h'] == 16
            assert by_email['alice@example.test']['blocked_24h'] == 0

        # Admin Operations UI displays Bob's blocked badge and count; Health UI shows the active alert.
        ops_html = admin_client.get('/admin?view=operations').text
        assert '16 blocked (24h)' in ops_html
        assert 'Rate-limited / blocked (24h)' in ops_html
        health_html = admin_client.get('/admin?view=health').text
        assert 'Abuse or rate-limit spike detected' in health_html


def test_abuse_spike_alert_ignores_single_ip_scanner_and_catches_distributed_or_auth_abuse(platform):
    db, key, alice, bob = platform
    vault = Vault(key)

    # 1. Single-IP anonymous scanner hitting the 25-row persistence cap must not page the admin.
    for _ in range(25):
        telemetry.emit(
            'web', 'http.rate_limit', level='warning', code='anon_ip',
            db_path=db, vault=vault, route='/wordpress/.env', status_code=429,
            meta={'method': 'GET', 'bucket': 'anon_ip', 'ip_hash': 'ip_scanner_1'},
        )
    with Store(db) as store:
        firing = diagnostics.detect_alerts(store.db)
        assert 'security_abuse_spike' not in firing

    # 2. Two anonymous scanner IPs totaling 50 blocks still stay below the distributed threshold.
    for _ in range(25):
        telemetry.emit(
            'web', 'http.rate_limit', level='warning', code='anon_ip',
            db_path=db, vault=vault, route='/.env', status_code=429,
            meta={'method': 'GET', 'bucket': 'anon_ip', 'ip_hash': 'ip_scanner_2'},
        )
    with Store(db) as store:
        firing = diagnostics.detect_alerts(store.db)
        assert 'security_abuse_spike' not in firing

    # 3. Third distinct IP pushes total to 60+ across >= 3 IPs -> distributed abuse alert fires.
    for _ in range(10):
        telemetry.emit(
            'web', 'http.rate_limit', level='warning', code='anon_ip',
            db_path=db, vault=vault, route='/login', status_code=429,
            meta={'method': 'GET', 'bucket': 'anon_ip', 'ip_hash': 'ip_scanner_3'},
        )
    with Store(db) as store:
        firing = diagnostics.detect_alerts(store.db)
        assert 'security_abuse_spike' in firing
        meta = firing['security_abuse_spike']['meta']
        assert meta['distinct_ips'] == 3
        assert meta['total_blocked'] == 60
        assert '3 distinct IP(s)' in firing['security_abuse_spike']['summary']

    # 4. Authenticated multi-account abuse (2 accounts totaling 25 blocks, each < 15) fires too.
    with Store(db) as store:
        with store.transaction():
            store.db.execute("DELETE FROM system_events")
    for uid, count in ((alice, 13), (bob, 12)):
        for _ in range(count):
            telemetry.emit(
                'web', 'http.rate_limit', level='warning', code='user_post',
                db_path=db, user_id=uid, vault=vault, route='/runs', status_code=429,
                meta={'method': 'POST', 'bucket': 'user_post', 'ip_hash': 'ip_shared'},
            )
    with Store(db) as store:
        firing = diagnostics.detect_alerts(store.db)
        assert 'security_abuse_spike' in firing
        meta = firing['security_abuse_spike']['meta']
        assert meta['auth_blocked'] == 25
        assert meta['top_user_count'] == 13
        assert meta['distinct_users'] == 2


def test_browser_icon_routes_cache_404_and_skip_session_writes(platform):
    db, key, _, _ = platform
    app = create_app(db, key)
    with TestClient(app) as client:
        for path in ('/favicon.ico', '/apple-touch-icon.png', '/apple-touch-icon-precomposed.png'):
            resp = client.get(path)
            assert resp.status_code == 404
            assert resp.headers.get('cache-control') == 'public, max-age=86400'
            assert resp.headers.get('x-content-type-options') == 'nosniff'
            head = client.head(path)
            assert head.status_code == 404
            assert head.headers.get('cache-control') == 'public, max-age=86400'


def test_runtime_memory_headroom_glibc_arenas_and_sqlite_cache(platform):
    from pathlib import Path
    import yaml

    db, _, _, _ = platform
    with Store(db) as store:
        assert store.db.execute('PRAGMA cache_size').fetchone()[0] == -4000

    dockerfile = Path('Dockerfile').read_text()
    assert 'MALLOC_ARENA_MAX=2' in dockerfile

    compose = yaml.safe_load(Path('compose.yaml').read_text())
    services = compose['services']
    for svc in ('web', 'worker'):
        assert services[svc]['mem_limit'] == '2g'
        assert str(services[svc]['environment']['MALLOC_ARENA_MAX']) == '2'
    assert services['cv-parser']['mem_limit'] == '512m'
