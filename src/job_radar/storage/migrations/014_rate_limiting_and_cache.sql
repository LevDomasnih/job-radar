-- Shared public Freehire query cache, cross-process provider rate-limit gate,
-- and queue priority/deferral metadata on app_runs.
-- Strictly content-free and decoupled from per-tenant account erasure.

CREATE TABLE source_query_cache (
    request_hash TEXT PRIMARY KEY,
    response_json TEXT NOT NULL CHECK(json_valid(response_json)),
    fetched_at REAL NOT NULL,
    expires_at REAL NOT NULL
);

CREATE TABLE provider_rate_limits (
    provider TEXT PRIMARY KEY,
    next_allowed_at REAL NOT NULL DEFAULT 0,
    cooldown_until REAL NOT NULL DEFAULT 0,
    consecutive_429 INTEGER NOT NULL DEFAULT 0,
    total_429 INTEGER NOT NULL DEFAULT 0,
    cache_hits INTEGER NOT NULL DEFAULT 0,
    cache_misses INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);

CREATE TABLE provider_rate_events (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    user_hash TEXT,
    status_code INTEGER NOT NULL,
    ts REAL NOT NULL
);

ALTER TABLE app_runs ADD COLUMN priority INTEGER NOT NULL DEFAULT 1;
ALTER TABLE app_runs ADD COLUMN not_before REAL NOT NULL DEFAULT 0;
ALTER TABLE app_runs ADD COLUMN defer_count INTEGER NOT NULL DEFAULT 0;

CREATE INDEX source_query_cache_expiry ON source_query_cache(expires_at);
CREATE INDEX provider_rate_events_lookup ON provider_rate_events(provider, ts DESC);
CREATE INDEX app_runs_claim ON app_runs(status, not_before, priority, created_at);
