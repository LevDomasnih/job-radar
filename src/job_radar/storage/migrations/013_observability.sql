-- Operator-owned operational telemetry, service heartbeats and deduplicated admin alerts.
-- Strictly content-free: no user_id foreign keys, credentials, emails, prompts or workspace text.

CREATE TABLE service_heartbeats (
    service TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'ok',
    heartbeat REAL NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(meta_json))
);

CREATE TABLE system_events (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    ts REAL NOT NULL,
    service TEXT NOT NULL,
    level TEXT NOT NULL CHECK(level IN ('info','warning','error','critical')),
    event TEXT NOT NULL,
    code TEXT,
    request_id TEXT,
    run_id TEXT,
    user_hash TEXT,
    route TEXT,
    status_code INTEGER,
    duration_ms INTEGER,
    exc_type TEXT,
    location TEXT,
    meta_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(meta_json))
);

CREATE TABLE admin_alerts (
    fingerprint TEXT PRIMARY KEY,
    severity TEXT NOT NULL CHECK(severity IN ('warning','critical')),
    status TEXT NOT NULL CHECK(status IN ('firing','resolved')),
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_notified_at REAL NOT NULL DEFAULT 0,
    resolved_at TEXT,
    occurrences INTEGER NOT NULL DEFAULT 1,
    email_status TEXT NOT NULL DEFAULT 'pending' CHECK(email_status IN ('pending','sending','sent','failed','uncertain','suppressed')),
    email_error_code TEXT,
    email_kind TEXT NOT NULL DEFAULT 'firing' CHECK(email_kind IN ('firing','reminder','resolved')),
    meta_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(meta_json))
);

CREATE TABLE admin_alert_sends (
    id INTEGER PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    kind TEXT NOT NULL,
    sent_at REAL NOT NULL,
    status TEXT NOT NULL,
    error_code TEXT
);

CREATE INDEX system_events_ts ON system_events(ts DESC);
CREATE INDEX system_events_level_ts ON system_events(level, ts DESC);
CREATE INDEX system_events_event_ts ON system_events(event, ts DESC);
CREATE INDEX system_events_request_id ON system_events(request_id) WHERE request_id IS NOT NULL;
CREATE INDEX system_events_run_id ON system_events(run_id) WHERE run_id IS NOT NULL;
CREATE INDEX admin_alert_sends_time ON admin_alert_sends(sent_at DESC);
