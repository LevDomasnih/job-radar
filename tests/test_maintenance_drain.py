"""Tests for cooperative deployment/maintenance drain, CLI commands, worker behavior, and UI."""
from datetime import UTC, datetime, timedelta
import json
import re
import threading
import time

from fastapi.testclient import TestClient

from job_radar import cli
from job_radar.platform import diagnostics, maintenance, mail
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from job_radar.platform.worker import mail_cycle, worker
from job_radar.storage.repository import now
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in


def _csrf(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match, "Missing CSRF token"
    return match.group(1)


def test_drain_status_preserves_queued_runs_and_tracks_in_flight_work(platform):
    db, _key, alice, _bob = platform
    with Store(db) as store:
        assert not maintenance.is_draining(store)
        snap = maintenance.status(store)
        assert snap["draining"] is False and snap["drained"] is False

        # Queued runs must NOT block cutover; running runs and sending deliveries DO.
        with store.transaction():
            store.db.execute(
                "INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at) VALUES (?,?,?,?,?,?)",
                ("r-queued", alice, "pipeline", "queued", Settings().model_dump_json(), now()),
            )
        snap = maintenance.begin_drain(store, reason="release")
        assert snap["draining"] is True
        assert snap["queued_runs"] == 1
        assert snap["in_flight_work"] == 0
        assert snap["drained"] is True

        # A running pipeline keeps drained=False until finished.
        with store.transaction():
            store.db.execute(
                "INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at) VALUES (?,?,?,?,?,?)",
                ("r-running", alice, "pipeline", "running", Settings().model_dump_json(), now()),
            )
        snap = maintenance.status(store)
        assert snap["running_runs"] == 1
        assert snap["in_flight_work"] == 1
        assert snap["drained"] is False

        # Mark running pipeline complete; add a sending delivery.
        with store.transaction():
            store.db.execute("UPDATE app_runs SET status='complete' WHERE id='r-running'")
            store.db.execute(
                "INSERT INTO deliveries (user_id,run_id,fingerprint,status,payload_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                (alice, "r-running", "fp-send", "sending", "{}", now(), now()),
            )
        snap = maintenance.status(store)
        assert snap["running_runs"] == 0
        assert snap["sending_deliveries"] == 1
        assert snap["in_flight_work"] == 1
        assert snap["drained"] is False

        # Finish sending delivery -> drained!
        with store.transaction():
            store.db.execute("UPDATE deliveries SET status='sent' WHERE fingerprint='fp-send'")
        snap = maintenance.status(store)
        assert snap["in_flight_work"] == 0
        assert snap["drained"] is True

        ended = maintenance.end_drain(store)
        assert ended["draining"] is False and ended["state"] == "active"


def test_worker_and_mail_cycle_pause_claims_while_draining(platform):
    db, key, alice, _bob = platform
    vault = Vault(key)
    with Store(db) as store:
        with store.transaction():
            store.db.execute(
                "INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at) VALUES (?,?,?,?,?,?)",
                ("r-keep-queued", alice, "collect", "queued", Settings().model_dump_json(), now()),
            )
            store.db.execute(
                "INSERT INTO pipeline_schedules (user_id,enabled,interval_days,interval_value,interval_unit,mode_selected,next_run_at,updated_at) "
                "VALUES (?,1,1,1,'days',1,?,?)",
                (alice, time.time() - 60, now()),
            )
        maintenance.begin_drain(store, reason="release")

    # Single worker cycle during drain must leave queued run untouched and report drained heartbeat.
    worker(db, key, once=True)

    with Store(db) as store:
        run_row = store.db.execute("SELECT status FROM app_runs WHERE id='r-keep-queued'").fetchone()
        assert run_row["status"] == "queued"
        assert store.db.execute("SELECT count(*) FROM app_runs").fetchone()[0] == 1  # schedule did not fire
        hb = store.db.execute("SELECT status FROM service_heartbeats WHERE service='worker'").fetchone()
        assert hb and hb["status"] == "drained"

        # mail_cycle skips claiming new outbox items while draining.
        cfg = mail.configuration(store)
        stopping = threading.Event()
        assert mail_cycle(store, vault, cfg, stopping) is False


def test_cli_migrate_and_drain_wait_and_timeout(platform, capsys):
    db, _key, alice, _bob = platform

    # job-radar migrate
    assert cli.main(["--db", str(db), "migrate"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "ok" and out["schema_version"]

    # job-radar drain --start / --status / --cancel
    assert cli.main(["--db", str(db), "drain", "--start", "--reason", "upgrade"]) == 0
    started = json.loads(capsys.readouterr().out)
    assert started["draining"] is True and started["reason"] == "upgrade" and started["drained"] is True

    assert cli.main(["--db", str(db), "drain", "--status"]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["draining"] is True

    # Timeout exit code 2 when an active running pipeline does not finish before timeout.
    with Store(db) as store, store.transaction():
        store.db.execute(
            "INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at) VALUES (?,?,?,?,?,?)",
            ("r-active", alice, "pipeline", "running", Settings().model_dump_json(), now()),
        )
    assert cli.main(["--db", str(db), "drain", "--wait", "--timeout", "0.15", "--poll", "0.05"]) == 2
    timed = json.loads(capsys.readouterr().out)
    assert timed.get("timed_out") is True and timed["drained"] is False

    # Wait succeeds (exit 0) as soon as the running pipeline finishes in background.
    def finish_soon():
        time.sleep(0.1)
        with Store(db) as s, s.transaction():
            s.db.execute("UPDATE app_runs SET status='complete' WHERE id='r-active'")

    t = threading.Thread(target=finish_soon)
    t.start()
    try:
        assert cli.main(["--db", str(db), "drain", "--wait", "--timeout", "2.0", "--poll", "0.05"]) == 0
        done = json.loads(capsys.readouterr().out)
        assert done["drained"] is True
    finally:
        t.join()

    assert cli.main(["--db", str(db), "drain", "--cancel"]) == 0
    resumed = json.loads(capsys.readouterr().out)
    assert resumed["draining"] is False


def test_diagnostics_suppresses_stuck_queue_alert_while_draining(platform):
    db, _key, alice, _bob = platform
    old_stamp = (datetime.now(UTC) - timedelta(minutes=30)).isoformat()
    with Store(db) as store:
        with store.transaction():
            store.db.execute(
                "INSERT INTO app_runs (id,user_id,mode,status,settings_json,created_at) VALUES (?,?,?,?,?,?)",
                ("r-old-q", alice, "pipeline", "queued", Settings().model_dump_json(), old_stamp),
            )
        assert "runs_queue_stuck" in diagnostics.detect_alerts(store.db)

        maintenance.begin_drain(store, reason="release")
        assert "runs_queue_stuck" not in diagnostics.detect_alerts(store.db)
        snap = diagnostics.snapshot(store.db, db_path=db)
        assert snap["maintenance"]["draining"] is True
        md = diagnostics.format_markdown(snap)
        assert "Maintenance drain: `draining`" in md


def test_admin_health_drain_toggle_and_user_draining_banner(platform):
    db, key, _alice, _bob = platform
    app = create_app(db, key)

    # Non-admin cannot toggle maintenance drain.
    with TestClient(app) as bob_client:
        sign_in(bob_client, "bob@example.test")
        ov = bob_client.get("/overview")
        assert "data-deploy-draining" not in ov.text
        csrf = _csrf(ov.text)
        assert bob_client.post("/admin/maintenance/drain", data={"csrf": csrf, "action": "start"}).status_code == 403

    with TestClient(app) as admin_client, TestClient(app) as bob_client:
        sign_in(admin_client, "alice@example.test")
        sign_in(bob_client, "bob@example.test")

        health = admin_client.get("/admin?view=health")
        assert health.status_code == 200
        assert "Deployment &amp; maintenance drain" in health.text
        assert "Pause new runs for maintenance" in health.text

        # Admin starts maintenance drain.
        start_resp = admin_client.post(
            "/admin/maintenance/drain",
            data={"csrf": _csrf(health.text), "action": "start"},
            follow_redirects=False,
        )
        assert start_resp.status_code == 303
        assert start_resp.headers["location"] == "/admin?view=health&saved=1"

        # Active user sees subtle draining notice while continuing to browse normally.
        bob_ov = bob_client.get("/overview")
        assert bob_ov.status_code == 200
        assert "data-deploy-draining" in bob_ov.text
        assert "active pipelines are finishing first" in bob_ov.text

        # Admin sees drained readiness and Resume button.
        draining_health = admin_client.get("/admin?view=health")
        assert "Draining · ready to restart" in draining_health.text
        assert "Resume normal processing" in draining_health.text

        # Admin resumes normal processing.
        end_resp = admin_client.post(
            "/admin/maintenance/drain",
            data={"csrf": _csrf(draining_health.text), "action": "cancel"},
            follow_redirects=False,
        )
        assert end_resp.status_code == 303
        assert "data-deploy-draining" not in bob_client.get("/overview").text

        with Store(db) as store:
            actions = {r["action"] for r in store.db.execute("SELECT action FROM admin_operation_events").fetchall()}
            assert {"maintenance_drain_start", "maintenance_drain_end"} <= actions
