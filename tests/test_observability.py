"""Tests for structured JSONL telemetry, system health analytics, email-only admin alerts and diagnose CLI."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import os
import stat
import sqlite3
import time

from fastapi.testclient import TestClient
import pytest

from job_radar.cli import main as cli_main
from job_radar.platform import diagnostics, mail, telemetry
from job_radar.platform.models import Settings
from job_radar.platform.run_execution import execute_run
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.storage.repository import now
from job_radar.web.app import create_app


@pytest.fixture(autouse=True)
def _cleanup_telemetry_handlers():
    yield
    telemetry.close_handlers()


def _make_store(tmp_path):
    db_path = tmp_path / "app.sqlite3"
    key_path = tmp_path / "master.key"
    store = Store(db_path)
    vault = Vault(key_path)
    return db_path, key_path, store, vault


def test_jsonl_permissions_and_redaction(tmp_path):
    db_path, _, store, vault = _make_store(tmp_path)
    with store:
        secret_token = "sk-or-v1-SUPERSECRETTOKEN123"
        try:
            raise RuntimeError(f"Bearer {secret_token} https://api.telegram.org/bot999:SECRET/getMe?token=abc")
        except RuntimeError as exc:
            telemetry.emit(
                "worker",
                "run.unexpected_error",
                level="error",
                db_path=db_path,
                store=store,
                code="run_error",
                run_id="run-123",
                user_id="user-abc",
                vault=vault,
                route="/verify-email?token=SECRET_VERIFY",
                exc=exc,
                meta={
                    "safe_count": 3,
                    "api_key": secret_token,
                    "password": "my-password-123",
                    "email": "alice@example.com",
                    "cv_text": "Private CV text",
                    "url_like": "https://example.com/path?token=LEAKED",
                },
            )
        log_path = telemetry.log_file("worker", db_path)
        assert log_path is not None and log_path.is_file()
        assert stat.S_IMODE(log_path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(log_path.stat().st_mode) == 0o600
        raw_log = log_path.read_text(encoding="utf-8")
        for forbidden in (secret_token, "SECRET_VERIFY", "my-password-123", "alice@example.com", "Private CV text", "LEAKED", "user-abc"):
            assert forbidden not in raw_log

        entry = json.loads(raw_log.strip().splitlines()[-1])
        assert entry["route"] == "/verify-email"
        assert entry["exc_type"] == "RuntimeError"
        assert entry["user_hash"].startswith("u_")
        assert entry["meta"]["safe_count"] == 3
        assert entry["meta"]["url_like"] == "https://example.com/path"
        assert entry["meta"]["traceback"]

        row = store.db.execute("SELECT * FROM system_events WHERE event='run.unexpected_error'").fetchone()
        assert row is not None
        assert row["user_hash"] == entry["user_hash"]
        assert row["route"] == "/verify-email"
        assert secret_token not in row["meta_json"]


def test_event_retention_pruning(tmp_path):
    _, _, store, _ = _make_store(tmp_path)
    with store:
        base_ts = 1_800_000_000.0
        old_ts = base_ts - 40 * 86400
        with store.transaction():
            for i in range(5):
                store.db.execute(
                    "INSERT INTO system_events (created_at,ts,service,level,event,meta_json) VALUES (?,?, 'web', 'info', 'old.ev', '{}')",
                    (now(), old_ts + i),
                )
            for i in range(15):
                store.db.execute(
                    "INSERT INTO system_events (created_at,ts,service,level,event,meta_json) VALUES (?,?, 'web', 'info', 'new.ev', '{}')",
                    (now(), base_ts - 100 + i),
                )
        removed = telemetry.prune_events(store, now_ts=base_ts, retention_days=30, max_rows=10)
        assert removed == 10
        remaining = store.db.execute("SELECT count(*) FROM system_events").fetchone()[0]
        assert remaining == 10
        assert store.db.execute("SELECT count(*) FROM system_events WHERE event='old.ev'").fetchone()[0] == 0


def test_web_unhandled_500_middleware_and_admin_health_page(tmp_path):
    db_path, key_path, store, _ = _make_store(tmp_path)
    with store:
        admin_id = store.create_user("admin@example.com", "AdminPass12345!", True)
        user_id = store.create_user("member@example.com", "MemberPass12345!", False)
        with store.transaction():
            store.db.execute("UPDATE users SET approval_status='approved',email_verified_at=? WHERE id IN (?,?)", (now(), admin_id, user_id))
            store.db.execute("INSERT INTO worker_state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat", (time.time(),))

    app = create_app(db_path=db_path, key_path=key_path, secure_cookies=False)

    @app.get("/_test_boom/{item_id}")
    def _boom(item_id: int):
        raise ZeroDivisionError("SECRET_INTERNAL_DETAIL_999")

    client = TestClient(app, raise_server_exceptions=False)
    # Normal GET /login produces zero system_events writes
    resp_login = client.get("/login")
    assert resp_login.status_code == 200
    with Store(db_path) as check:
        assert check.db.execute("SELECT count(*) FROM system_events").fetchone()[0] == 0

    # Unhandled 500 records sanitized event + returns reference ID + security headers
    resp_500 = client.get("/_test_boom/42?token=SHOULD_NOT_APPEAR")
    assert resp_500.status_code == 500
    req_id = resp_500.headers.get("X-Request-Id")
    assert req_id
    assert req_id in resp_500.text
    assert "SECRET_INTERNAL_DETAIL_999" not in resp_500.text
    assert resp_500.headers.get("X-Frame-Options") == "DENY"

    with Store(db_path) as check:
        ev = check.db.execute("SELECT * FROM system_events WHERE event='http.5xx'").fetchone()
        assert ev is not None
        assert ev["request_id"] == req_id
        assert ev["route"] == "/_test_boom/{item_id}"
        assert ev["exc_type"] == "ZeroDivisionError"
        assert "SHOULD_NOT_APPEAR" not in ev["meta_json"]
        assert "SECRET_INTERNAL_DETAIL_999" not in ev["meta_json"]

    # Unauthenticated /admin?view=health redirects to login
    assert client.get("/admin?view=health", follow_redirects=False).status_code == 303

    # Sign in as non-admin -> 403
    csrf = client.get("/login").cookies.get("jr_login_csrf", "")
    r = client.post("/login", data={"csrf": csrf, "email": "member@example.com", "password": "MemberPass12345!"}, follow_redirects=False)
    assert r.status_code == 303
    assert client.get("/admin?view=health").status_code == 403

    # Sign in as admin -> 200 System health page
    admin_client = TestClient(app, raise_server_exceptions=False)
    csrf2 = admin_client.get("/login").cookies.get("jr_login_csrf", "")
    r2 = admin_client.post("/login", data={"csrf": csrf2, "email": "admin@example.com", "password": "AdminPass12345!"}, follow_redirects=False)
    assert r2.status_code == 303
    health_resp = admin_client.get("/admin?view=health&window=24h")
    assert health_resp.status_code == 200
    assert "System health." in health_resp.text
    assert "http.5xx" in health_resp.text
    assert req_id in health_resp.text
    assert "SECRET_INTERNAL_DETAIL_999" not in health_resp.text


def test_run_execution_logs_unexpected_crash(tmp_path, monkeypatch):
    db_path, key_path, store, vault = _make_store(tmp_path)
    with store:
        uid = store.create_user("runner@example.com", "RunnerPass12345!", False)
        with store.transaction():
            store.db.execute("UPDATE users SET approval_status='approved',email_verified_at=? WHERE id=?", (now(), uid))
        run_id = "run-crash-test-1"
        with store.transaction():
            store.db.execute(
                "INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at) VALUES (?,?, 'evaluate', 'running', ?, ?)",
                (run_id, uid, Settings().model_dump_json(), now()),
            )
        run = dict(store.db.execute("SELECT * FROM app_runs WHERE id=?", (run_id,)).fetchone())

        def _boom(*args, **kwargs):
            raise RuntimeError("RAW_KEY_DO_NOT_LOG")

        monkeypatch.setattr("job_radar.platform.run_execution.plan_queue", _boom)
        status = execute_run(store, vault, run)
        assert status == "failed"
        ev = store.db.execute("SELECT * FROM system_events WHERE event='run.unexpected_error'").fetchone()
        assert ev is not None
        assert ev["run_id"] == run_id
        assert ev["exc_type"] == "RuntimeError"
        assert "RAW_KEY_DO_NOT_LOG" not in ev["meta_json"]


def test_alert_evaluation_dedup_email_and_recovery(tmp_path, monkeypatch):
    _, _, store, _ = _make_store(tmp_path)
    monkeypatch.setenv("ADMIN_ALERT_EMAIL", "ops@example.com")
    mail_config = mail.Config("smtp.example.com", 587, "user", "pass", "noreply@example.com", "https://jobs.example.com")
    sent_messages: list[dict] = []

    def fake_send(config, row):
        # Also verify message() renders cleanly with operator footer
        raw_bytes = mail.message(config, row)
        assert b"ADMIN_ALERT_EMAIL" in raw_bytes
        sent_messages.append(dict(row))
        return "sent", None

    t0 = 1_800_000_000.0
    with store:
        u1 = store.create_user("u1@example.com", "UserOnePass1234!", False)
        u2 = store.create_user("u2@example.com", "UserTwoPass1234!", False)
        # Single-user provider_error should NOT trigger systemic alert
        with store.transaction():
            store.db.execute(
                "INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at,progress_json) VALUES (?,?, 'pipeline', 'partial', '{}', ?, ?)",
                ("r1", u1, datetime.fromtimestamp(t0 - 60, UTC).isoformat(), json.dumps({"failure_code": "provider_error"})),
            )
        firing = diagnostics.evaluate_health(store, now_ts=t0)
        assert "systemic_provider_error" not in firing

        # Second distinct user hitting provider_error triggers systemic alert + a 5xx triggers critical alert
        with store.transaction():
            store.db.execute(
                "INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at,progress_json) VALUES (?,?, 'pipeline', 'partial', '{}', ?, ?)",
                ("r2", u2, datetime.fromtimestamp(t0 - 30, UTC).isoformat(), json.dumps({"failure_code": "provider_error"})),
            )
            store.db.execute(
                "INSERT INTO system_events (created_at,ts,service,level,event,request_id,route,status_code,exc_type,location,meta_json) "
                "VALUES (?,?, 'web', 'error', 'http.5xx', 'req001', '/runs', 500, 'KeyError', 'web/run_routes.py:10', '{}')",
                (now(), t0 - 10),
            )
        firing = diagnostics.evaluate_health(store, now_ts=t0)
        assert "systemic_provider_error" in firing
        assert "web_5xx:/runs:KeyError" in firing

        # Critical alert is sent first, then warning
        assert diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t0)
        assert diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t0 + 1)
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t0 + 2)
        assert len(sent_messages) == 2
        assert "[Job Radar CRITICAL]" in sent_messages[0]["subject"]
        assert "[Job Radar WARNING]" in sent_messages[1]["subject"]

        # Re-evaluating 5 minutes later does NOT resend (cooldown active)
        diagnostics.evaluate_health(store, now_ts=t0 + 300)
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t0 + 300)

        # Once condition ages out (> 15m for 5xx), alert transitions to resolved and sends RESOLVED email
        t_later = t0 + 1200
        diagnostics.evaluate_health(store, now_ts=t_later)
        assert diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t_later)
        assert "[Job Radar RESOLVED]" in sent_messages[-1]["subject"]

        # Worker restart marks sending alert uncertain (never replays automatically)
        with store.transaction():
            store.db.execute("UPDATE admin_alerts SET email_status='sending' WHERE fingerprint='systemic_provider_error'")
        diagnostics.recover_alerts(store)
        row = store.db.execute("SELECT email_status, email_error_code FROM admin_alerts WHERE fingerprint='systemic_provider_error'").fetchone()
        assert row["email_status"] == "uncertain"
        assert row["email_error_code"] == "worker_restarted"


def test_daily_health_digest_opt_in(tmp_path, monkeypatch):
    _, _, store, _ = _make_store(tmp_path)
    monkeypatch.setenv("ADMIN_ALERT_EMAIL", "ops@example.com")
    monkeypatch.setenv("ADMIN_HEALTH_DIGEST_UTC_HOUR", "7")
    mail_config = mail.Config("smtp.example.com", 587, "user", "pass", "noreply@example.com", "https://jobs.example.com")
    sent: list[dict] = []

    def fake_send(config, row):
        sent.append(dict(row))
        return "sent", None

    t_06 = datetime(2026, 11, 27, 6, 30, tzinfo=UTC).timestamp()
    t_07 = datetime(2026, 11, 27, 7, 5, tzinfo=UTC).timestamp()
    with store:
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t_06)
        assert diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t_07)
        assert len(sent) == 1
        assert "[Job Radar Daily Health:" in sent[0]["subject"]
        # Does not resend same day
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t_07 + 600)


def test_cli_diagnose_readonly_json_and_md(tmp_path, capsys):
    db_path, _, store, vault = _make_store(tmp_path)
    with store:
        telemetry.emit("web", "http.5xx", level="error", db_path=db_path, store=store, request_id="trace99", route="/overview", status_code=500, exc_type="ValueError")

    rc = cli_main(["--db", str(db_path), "diagnose", "--since", "24h", "--format", "json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["events"]["counts_by_level"]["error"] == 1
    assert payload["logs"] and payload["logs"][-1]["request_id"] == "trace99"

    rc_trace = cli_main(["--db", str(db_path), "diagnose", "--trace", "trace99", "--format", "md"])
    assert rc_trace == 0
    md = capsys.readouterr().out
    assert "trace99" in md
    assert "Job Radar Health Snapshot" in md


def test_telegram_poll_error_requires_sustained_failures_and_hold_down(tmp_path, monkeypatch):
    _, _, store, _ = _make_store(tmp_path)
    monkeypatch.setenv("ADMIN_ALERT_EMAIL", "ops@example.com")
    mail_config = mail.Config("smtp.example.com", 587, "user", "pass", "noreply@example.com", "https://jobs.example.com")
    sent: list[dict] = []

    def fake_send(config, row):
        sent.append(dict(row))
        return "sent", None

    t0 = 1_800_000_000.0
    with store:
        u1 = store.create_user("bot@example.com", "BotUserPass1234!", False)
        with store.transaction():
            store.db.execute("INSERT INTO telegram_bot_state (bot_key, error, last_poll) VALUES ('bot1', 'network_error', ?)", (t0 - 10,))
            store.db.execute("INSERT INTO telegram_command_accounts (user_id, bot_key, controller_id, activated_at) VALUES (?, 'bot1', '12345', ?)", (u1, t0 - 1000))
            store.db.execute(
                "INSERT INTO system_events (created_at,ts,service,level,event,code,meta_json) VALUES (?,?,'web','warning','telegram.poll_error','network_error','{}')",
                (now(), t0 - 10),
            )

        # Single transient poll error does not even fire an alert.
        assert "telegram_bot_poll_error" not in diagnostics.evaluate_health(store, now_ts=t0)
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t0)
        assert sent == []

        # Three poll errors in 15m fire the alert, but hold off emailing for 5 minutes.
        with store.transaction():
            for delta in (20, 30):
                store.db.execute(
                    "INSERT INTO system_events (created_at,ts,service,level,event,code,meta_json) VALUES (?,?,'web','warning','telegram.poll_error','network_error','{}')",
                    (now(), t0 - delta),
                )
        firing = diagnostics.evaluate_health(store, now_ts=t0)
        assert "telegram_bot_poll_error" in firing
        assert store.db.execute("SELECT email_status FROM admin_alerts WHERE fingerprint='telegram_bot_poll_error'").fetchone()[0] == "suppressed"
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t0)

        # Still holding at 2 minutes; if it clears at 3 minutes, zero emails are sent.
        diagnostics.evaluate_health(store, now_ts=t0 + 120)
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t0 + 120)
        with store.transaction():
            store.db.execute("UPDATE telegram_bot_state SET error=NULL WHERE bot_key='bot1'")
        diagnostics.evaluate_health(store, now_ts=t0 + 180)
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t0 + 180)
        assert sent == []

        # Sustained failure past 5 minutes flips to pending and emails, then sends RESOLVED once cleared.
        t1 = t0 + 1000
        with store.transaction():
            store.db.execute("UPDATE telegram_bot_state SET error='webhook_active', last_poll=? WHERE bot_key='bot1'", (t1 - 5,))
        assert "telegram_bot_poll_error" in diagnostics.evaluate_health(store, now_ts=t1)
        assert not diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t1)
        diagnostics.evaluate_health(store, now_ts=t1 + 305)
        assert diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t1 + 305)
        assert len(sent) == 1 and "[Job Radar WARNING]" in sent[0]["subject"]
        with store.transaction():
            store.db.execute("UPDATE telegram_bot_state SET error=NULL WHERE bot_key='bot1'")
        diagnostics.evaluate_health(store, now_ts=t1 + 365)
        assert diagnostics.process_alert_email(store, mail_config, send_mail=fake_send, now_ts=t1 + 365)
        assert len(sent) == 2 and "[Job Radar RESOLVED]" in sent[1]["subject"]


def test_cv_parser_live_socket_probe(tmp_path):
    import socket as sock_mod
    import struct
    import threading

    # Unmounted directory falls back to heartbeat status ("unknown" when absent).
    unmounted = str(tmp_path / "missing-dir" / "parser.sock")
    assert diagnostics._cv_parser_service_status({}, socket_path=unmounted)["status"] == "unknown"

    # Mounted directory without a listening socket reports offline.
    sock_dir = tmp_path / "cv-sock"
    sock_dir.mkdir()
    sock_path = str(sock_dir / "parser.sock")
    offline = diagnostics._cv_parser_service_status({}, socket_path=sock_path)
    assert offline["status"] == "offline" and offline["online"] is False

    # Ready Unix-socket responder reports online.
    server = sock_mod.socket(sock_mod.AF_UNIX, sock_mod.SOCK_STREAM)
    server.bind(sock_path)
    server.listen(1)

    def serve_once():
        conn, _ = server.accept()
        with conn:
            req = conn.recv(5)
            if req == b"H" + struct.pack("!I", 0):
                body = b'{"ready": true}'
                conn.sendall(struct.pack("!I", len(body)) + body)

    t = threading.Thread(target=serve_once, daemon=True)
    t.start()
    try:
        online = diagnostics._cv_parser_service_status({}, socket_path=sock_path)
        assert online["status"] == "online" and online["online"] is True
    finally:
        t.join(timeout=2)
        server.close()
