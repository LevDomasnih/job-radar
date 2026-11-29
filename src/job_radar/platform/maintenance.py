"""Cooperative maintenance/deployment drain state for zero-interruption releases."""
import json
import sqlite3
import time

from job_radar.platform import operations
from job_radar.storage.repository import now

DEPLOY_STATE_KEY = "deploy_state"
_SENDING_TABLES = (
    "deliveries",
    "email_deliveries",
    "approval_emails",
    "email_verifications",
    "password_resets",
    "admin_pending_notifications",
    "telegram_command_updates",
)


def _conn(db_or_store):
    return db_or_store.db if hasattr(db_or_store, "db") else db_or_store


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _raw_state(conn: sqlite3.Connection) -> dict:
    if not _table_exists(conn, "app_settings"):
        return {}
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (DEPLOY_STATE_KEY,)).fetchone()
    if not row:
        return {}
    try:
        parsed = json.loads(row[0])
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def is_draining(db_or_store) -> bool:
    return _raw_state(_conn(db_or_store)).get("state") == "draining"


def status(db_or_store) -> dict:
    """Read-only snapshot of maintenance drain state and active in-flight work.

    Queued runs are intentionally preserved across restarts and never block cutover;
    only running/cancelling pipelines and in-flight sending deliveries count as in-flight.
    """
    conn = _conn(db_or_store)
    state = _raw_state(conn)
    draining = state.get("state") == "draining"
    running_runs = 0
    queued_runs = 0
    if _table_exists(conn, "app_runs"):
        running_runs = conn.execute(
            "SELECT count(*) FROM app_runs WHERE status IN ('running', 'cancel_requested')"
        ).fetchone()[0]
        queued_runs = conn.execute(
            "SELECT count(*) FROM app_runs WHERE status='queued'"
        ).fetchone()[0]
    sending_deliveries = 0
    for table in _SENDING_TABLES:
        if _table_exists(conn, table):
            sending_deliveries += conn.execute(
                f"SELECT count(*) FROM {table} WHERE status='sending'"
            ).fetchone()[0]
    in_flight = running_runs + sending_deliveries
    return {
        "draining": draining,
        "state": "draining" if draining else "active",
        "reason": str(state.get("reason") or "") if draining else "",
        "started_at": state.get("started_at") if draining else None,
        "running_runs": running_runs,
        "queued_runs": queued_runs,
        "sending_deliveries": sending_deliveries,
        "in_flight_work": in_flight,
        "drained": draining and in_flight == 0,
    }


def begin_drain(store, *, reason: str = "release", actor_id: str | None = None) -> dict:
    cleaned = str(reason or "release").strip()[:120] or "release"
    payload = {"state": "draining", "reason": cleaned, "started_at": now()}
    with store.transaction():
        store.save_app_setting(DEPLOY_STATE_KEY, json.dumps(payload, sort_keys=True))
        if actor_id:
            operations.event(store, actor_id, actor_id, "maintenance_drain_start")
    return status(store)


def end_drain(store, *, actor_id: str | None = None) -> dict:
    with store.transaction():
        store.delete_app_setting(DEPLOY_STATE_KEY)
        if actor_id:
            operations.event(store, actor_id, actor_id, "maintenance_drain_end")
    return status(store)


def wait_until_drained(
    db_path,
    *,
    timeout_seconds: float = 960.0,
    poll_seconds: float = 2.0,
    reason: str = "release",
) -> dict:
    """Enter drain mode (if not already draining) and wait for in-flight work to finish."""
    from job_radar.platform.store import Store

    with Store(db_path) as store:
        if not is_draining(store):
            begin_drain(store, reason=reason)
    deadline = time.monotonic() + max(0.0, float(timeout_seconds))
    sleep_step = max(0.05, float(poll_seconds))
    while True:
        with Store(db_path) as store:
            snap = status(store)
        if not snap["draining"]:
            return {**snap, "cancelled": True}
        if snap["in_flight_work"] == 0:
            return snap
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return {**snap, "timed_out": True}
        time.sleep(min(sleep_step, remaining))
