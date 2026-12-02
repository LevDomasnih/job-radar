"""Sanitized, fail-open structured JSONL logging and bounded SQLite operational events."""
from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import hmac
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
import traceback

from job_radar.storage.repository import now

LOG_MAX_BYTES = 10 * 1024 * 1024
LOG_BACKUP_COUNT = 5
EVENT_RETENTION_DAYS = 30
EVENT_MAX_ROWS = 10_000
LEVEL_ORDER = {"info": 20, "warning": 30, "error": 40, "critical": 50}
SENSITIVE_KEY_RE = re.compile(
    r"(secret|token|password|passwd|cookie|authorization|api_?key|key_?file|email|recipient|"
    r"cv_?text|cv_?file|prompt|body|query_?string|raw_?url|bearer|ciphertext|session|csrf)",
    re.I,
)
_LOGGER_LOCK = threading.Lock()
_CONFIGURED_HANDLERS: dict[tuple[str, str], RotatingFileHandler] = {}
_PRUNE_LAST_AT: dict[str, float] = {}


def logs_dir(db_path: str | Path | None) -> Path | None:
    if not db_path or str(db_path) == ":memory:":
        return None
    return Path(db_path).resolve().parent / "logs"


def log_file(service: str, db_path: str | Path | None) -> Path | None:
    directory = logs_dir(db_path)
    if directory is None:
        return None
    safe_service = re.sub(r"[^a-z0-9_-]", "", service.lower()) or "app"
    return directory / f"{safe_service}.jsonl"


class PrivateRotatingFileHandler(RotatingFileHandler):
    """Rotating file handler that enforces 0700 dir and 0600 file permissions."""

    def _open(self):
        path = Path(self.baseFilename)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
        fd = os.open(self.baseFilename, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.chmod(self.baseFilename, 0o600)
        except OSError:
            pass
        return os.fdopen(fd, self.mode, encoding=self.encoding or "utf-8")

    def doRollover(self):
        super().doRollover()
        for index in range(1, self.backupCount + 1):
            rotated = Path(f"{self.baseFilename}.{index}")
            if rotated.exists():
                try:
                    os.chmod(rotated, 0o600)
                except OSError:
                    pass


def _jsonl_handler(service: str, db_path: str | Path | None) -> RotatingFileHandler | None:
    target = log_file(service, db_path)
    if target is None:
        return None
    cache_key = (service, str(target))
    with _LOGGER_LOCK:
        handler = _CONFIGURED_HANDLERS.get(cache_key)
        if handler is None:
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            handler = PrivateRotatingFileHandler(
                str(target),
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            _CONFIGURED_HANDLERS[cache_key] = handler
        return handler


def close_handlers() -> None:
    """Flush and close cached handlers (primarily for clean test teardown)."""
    with _LOGGER_LOCK:
        for handler in _CONFIGURED_HANDLERS.values():
            try:
                handler.close()
            except Exception:
                pass
        _CONFIGURED_HANDLERS.clear()


def user_hash(user_id: str | None, *, vault=None) -> str | None:
    """Pseudonymize a user_id for cross-event correlation without exposing PII."""
    if not user_id:
        return None
    raw = str(user_id).encode("utf-8")
    hmac_fn = getattr(vault, "telemetry_hmac_digest", None)
    if callable(hmac_fn):
        digest = hmac_fn(b"job-radar-user-hash-v1:" + raw)
    else:
        key = getattr(vault, "key", None)
        if isinstance(key, (bytes, bytearray)) and key:
            digest = hmac.new(bytes(key), b"job-radar-user-hash-v1:" + raw, hashlib.sha256).hexdigest()
        else:
            digest = hashlib.sha256(b"job-radar-user-hash-v1:" + raw).hexdigest()
    return f"u_{digest[:10]}"


def safe_traceback(exc: BaseException | None, *, max_frames: int = 15) -> tuple[str | None, list[str]]:
    """Extract frame-only stack locations without exception text, URLs or local variables."""
    if exc is None:
        return None, []
    frames = traceback.extract_tb(exc.__traceback__)
    formatted: list[str] = []
    app_location: str | None = None
    for frame in frames[-max_frames:]:
        filename = frame.filename.replace("\\", "/")
        marker = "/job_radar/"
        if marker in filename:
            rel = filename.split(marker, 1)[1]
            entry = f"{rel}:{frame.lineno} in {frame.name}"
            app_location = f"{rel}:{frame.lineno}"
        else:
            rel = Path(filename).name
            entry = f"{rel}:{frame.lineno} in {frame.name}"
        formatted.append(entry)
    location = app_location or (formatted[-1].split(" in ", 1)[0] if formatted else None)
    return location, formatted


def _sanitize_value(value, depth: int = 0):
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        # Strip query strings if anything URL-like slipped in.
        cleaned = value.split("?", 1)[0] if "://" in value else value
        return cleaned[:240]
    if depth >= 2:
        return str(type(value).__name__)
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item, depth + 1) for item in value[:20]]
    if isinstance(value, dict):
        result = {}
        for key, item in list(value.items())[:20]:
            name = str(key)[:64]
            if SENSITIVE_KEY_RE.search(name):
                continue
            result[name] = _sanitize_value(item, depth + 1)
        return result
    return type(value).__name__


def sanitize_meta(meta: dict | None) -> dict:
    if not isinstance(meta, dict):
        return {}
    cleaned = _sanitize_value(meta, depth=0)
    if not isinstance(cleaned, dict):
        return {}
    encoded = json.dumps(cleaned, ensure_ascii=True, separators=(",", ":"))
    if len(encoded) <= 4096:
        return cleaned
    return {"truncated": True, "keys": sorted(cleaned.keys())[:20]}


def _persist_event(store, db_path, row_values: tuple) -> None:
    sql = (
        "INSERT INTO system_events "
        "(created_at,ts,service,level,event,code,request_id,run_id,user_hash,route,status_code,duration_ms,exc_type,location,meta_json) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    )
    if store is not None:
        if store.db.in_transaction:
            store.db.execute(sql, row_values)
        else:
            with store.transaction():
                store.db.execute(sql, row_values)
        return
    if not db_path or str(db_path) == ":memory:":
        return
    conn = sqlite3.connect(str(db_path), timeout=2)
    try:
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=2000")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(sql, row_values)
        conn.commit()
    finally:
        conn.close()


def emit(
    service: str,
    event: str,
    *,
    level: str = "info",
    db_path: str | Path | None = None,
    store=None,
    code: str | None = None,
    request_id: str | None = None,
    run_id: str | None = None,
    user_id: str | None = None,
    vault=None,
    route: str | None = None,
    status_code: int | None = None,
    duration_ms: int | None = None,
    exc: BaseException | None = None,
    exc_type: str | None = None,
    location: str | None = None,
    meta: dict | None = None,
    persist: bool = True,
    mirror_stderr: bool = True,
) -> dict | None:
    """Emit a sanitized structured log record to JSONL and optionally SQLite. Never raises."""
    try:
        level_norm = level.lower() if level and level.lower() in LEVEL_ORDER else "info"
        stamp = time.time()
        created = now()
        uhash = user_hash(user_id, vault=vault)
        derived_location, tb_frames = safe_traceback(exc)
        final_exc_type = exc_type or (type(exc).__name__ if exc is not None else None)
        final_location = location or derived_location
        safe_meta = sanitize_meta(meta)
        if tb_frames:
            safe_meta["traceback"] = tb_frames
        raw_route = str(route).split("?", 1)[0] if route else None
        safe_route = re.sub(r"[\x00-\x1f\x7f`\s]+", "_", raw_route)[:200] if raw_route else None
        record = {
            "ts": created,
            "epoch": round(stamp, 3),
            "level": level_norm.upper(),
            "service": service,
            "event": event,
            "code": code,
            "request_id": request_id,
            "run_id": run_id,
            "user_hash": uhash,
            "route": safe_route,
            "status_code": int(status_code) if status_code is not None else None,
            "duration_ms": int(duration_ms) if duration_ms is not None else None,
            "exc_type": final_exc_type,
            "location": final_location,
            "meta": safe_meta,
        }
        line = json.dumps(record, ensure_ascii=True, separators=(",", ":"))
        handler = _jsonl_handler(service, db_path)
        if handler is not None:
            log_rec = logging.LogRecord(
                name=f"job_radar.telemetry.{service}",
                level=LEVEL_ORDER[level_norm],
                pathname="",
                lineno=0,
                msg=line,
                args=(),
                exc_info=None,
            )
            handler.handle(log_rec)
        if mirror_stderr and LEVEL_ORDER[level_norm] >= logging.WARNING:
            summary = f"{created} {level_norm.upper()} {service} {event}"
            if code:
                summary += f" code={code}"
            if safe_route:
                summary += f" route={safe_route}"
            if status_code is not None:
                summary += f" status={status_code}"
            if final_exc_type:
                summary += f" exc={final_exc_type}"
            if final_location:
                summary += f" at={final_location}"
            if request_id:
                summary += f" req={request_id}"
            if run_id:
                summary += f" run={run_id}"
            print(summary, file=sys.stderr)
        if persist and (store is not None or (db_path and str(db_path) != ":memory:")):
            _persist_event(
                store,
                db_path,
                (
                    created,
                    stamp,
                    service,
                    level_norm,
                    event,
                    code,
                    request_id,
                    run_id,
                    uhash,
                    safe_route,
                    int(status_code) if status_code is not None else None,
                    int(duration_ms) if duration_ms is not None else None,
                    final_exc_type,
                    final_location,
                    json.dumps(safe_meta, ensure_ascii=True, separators=(",", ":")),
                ),
            )
        return record
    except Exception:
        return None


def touch_heartbeat(
    service: str,
    *,
    db_path: str | Path | None = None,
    store=None,
    status: str = "ok",
    meta: dict | None = None,
) -> None:
    """Update service_heartbeats fail-open."""
    try:
        stamp = time.time()
        payload = json.dumps(sanitize_meta(meta), ensure_ascii=True, separators=(",", ":"))
        sql = (
            "INSERT INTO service_heartbeats (service,status,heartbeat,meta_json) VALUES (?,?,?,?) "
            "ON CONFLICT(service) DO UPDATE SET status=excluded.status,heartbeat=excluded.heartbeat,meta_json=excluded.meta_json"
        )
        if store is not None:
            if store.db.in_transaction:
                store.db.execute(sql, (service, status, stamp, payload))
            else:
                with store.transaction():
                    store.db.execute(sql, (service, status, stamp, payload))
            return
        if not db_path or str(db_path) == ":memory:":
            return
        conn = sqlite3.connect(str(db_path), timeout=2)
        try:
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=2000")
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(sql, (service, status, stamp, payload))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        return


def prune_events(store, *, now_ts: float | None = None, retention_days: int = EVENT_RETENTION_DAYS, max_rows: int = EVENT_MAX_ROWS) -> int:
    """Bound SQLite operational telemetry to retention_days and max_rows."""
    stamp = time.time() if now_ts is None else now_ts
    cutoff = stamp - retention_days * 86400
    with store.transaction():
        deleted = store.db.execute("DELETE FROM system_events WHERE ts < ?", (cutoff,)).rowcount
        overflow = store.db.execute(
            "DELETE FROM system_events WHERE id NOT IN (SELECT id FROM system_events ORDER BY id DESC LIMIT ?)",
            (max_rows,),
        ).rowcount
        store.db.execute("DELETE FROM admin_alert_sends WHERE sent_at < ?", (cutoff,))
        cutoff_iso = datetime.fromtimestamp(cutoff, UTC).isoformat()
        store.db.execute(
            "DELETE FROM admin_alerts WHERE status='resolved' AND resolved_at IS NOT NULL AND resolved_at < ?",
            (cutoff_iso,),
        )
    return (deleted or 0) + (overflow or 0)


def maybe_prune(store, key: str = "worker", *, interval: float = 3600.0, now_ts: float | None = None) -> bool:
    stamp = time.time() if now_ts is None else now_ts
    last = _PRUNE_LAST_AT.get(key, 0.0)
    if stamp - last < interval:
        return False
    _PRUNE_LAST_AT[key] = stamp
    try:
        prune_events(store, now_ts=stamp)
        return True
    except sqlite3.Error:
        return False


def read_jsonl_logs(
    db_path: str | Path | None,
    *,
    since_ts: float | None = None,
    trace_id: str | None = None,
    min_level: str = "warning",
    limit: int = 50,
    services: tuple[str, ...] = ("web", "worker"),
) -> list[dict]:
    """Read bounded, filtered JSONL log entries across current and first rotated files."""
    directory = logs_dir(db_path)
    if directory is None or not directory.exists():
        return []
    threshold = LEVEL_ORDER.get(min_level.lower(), logging.WARNING)
    entries: list[dict] = []
    for service in services:
        base = directory / f"{service}.jsonl"
        candidates = [base.with_name(f"{service}.jsonl.1"), base]
        for path in candidates:
            if not path.is_file():
                continue
            try:
                # Cap bytes read from tail to keep diagnostic runs fast and bounded.
                size = path.stat().st_size
                max_read = 2 * 1024 * 1024
                with path.open("rb") as stream:
                    if size > max_read:
                        stream.seek(size - max_read)
                        stream.readline()  # discard partial line
                    raw = stream.read().decode("utf-8", errors="replace")
            except OSError:
                continue
            for line in raw.splitlines():
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(item, dict):
                    continue
                if trace_id:
                    if item.get("request_id") != trace_id and item.get("run_id") != trace_id:
                        continue
                else:
                    item_level = LEVEL_ORDER.get(str(item.get("level", "")).lower(), 0)
                    if item_level < threshold:
                        continue
                    epoch = item.get("epoch")
                    if since_ts is not None and isinstance(epoch, (int, float)) and epoch < since_ts:
                        continue
                entries.append(item)
    entries.sort(key=lambda r: (r.get("epoch") or 0, r.get("ts") or ""))
    return entries[-limit:]
