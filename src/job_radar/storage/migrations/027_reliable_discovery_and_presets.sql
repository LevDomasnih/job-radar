-- Additive, no changes to account settings, history, balances or credentials.
CREATE TABLE ai_attempts (
    ledger_id INTEGER PRIMARY KEY REFERENCES usage_ledger(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    stage TEXT NOT NULL CHECK(stage IN ('jev','text')),
    semantic_key TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX ai_attempts_owner_key ON ai_attempts(user_id,job_id,stage,semantic_key,ledger_id);
ALTER TABLE app_runs ADD COLUMN retry_ai INTEGER NOT NULL DEFAULT 0 CHECK(retry_ai IN (0,1));
CREATE TABLE discovery_cursors (
    user_id TEXT NOT NULL REFERENCES users(id),
    query_key TEXT NOT NULL,
    next_offset INTEGER NOT NULL CHECK(next_offset BETWEEN 0 AND 10000),
    turn INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id,query_key)
);
ALTER TABLE ingestion_runs ADD COLUMN app_run_id TEXT REFERENCES app_runs(id);
ALTER TABLE ingestion_runs ADD COLUMN coverage_json TEXT NOT NULL DEFAULT '[]';
CREATE INDEX ingestion_app_run ON ingestion_runs(app_run_id);
CREATE TABLE search_presets (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL COLLATE NOCASE,
    searches_json TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id,name)
);
CREATE INDEX search_presets_owner ON search_presets(user_id,name);
