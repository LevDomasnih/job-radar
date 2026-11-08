CREATE TABLE users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    csrf TEXT NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE login_attempts (key TEXT PRIMARY KEY, failures INTEGER NOT NULL, reset_at REAL NOT NULL);
CREATE TABLE invitations (
    token_hash TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    expires_at REAL NOT NULL,
    created_by TEXT NOT NULL REFERENCES users(id),
    used_at TEXT
);
CREATE TABLE user_settings (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    settings_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE user_secrets (
    user_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    ciphertext TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id, kind)
);
CREATE TABLE user_jobs (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    state TEXT NOT NULL DEFAULT 'new',
    notes TEXT NOT NULL DEFAULT '',
    labels_json TEXT NOT NULL DEFAULT '[]',
    overrides_json TEXT NOT NULL DEFAULT '{}',
    snoozed_until TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id, job_id)
);
CREATE TABLE company_evidence (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    company TEXT NOT NULL,
    text TEXT NOT NULL,
    source_url TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    UNIQUE(user_id, company, source_url)
);
CREATE TABLE evaluations (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    evaluation_key TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    result_json TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    run_id TEXT REFERENCES app_runs(id),
    created_at TEXT NOT NULL,
    UNIQUE(user_id, job_id, evaluation_key)
);
CREATE INDEX evaluations_owner_job ON evaluations(user_id, job_id, id DESC);
CREATE TABLE app_runs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    settings_json TEXT NOT NULL,
    target_job_id INTEGER REFERENCES jobs(id),
    created_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT,
    heartbeat REAL,
    progress_json TEXT NOT NULL DEFAULT '{}',
    error TEXT
);
CREATE INDEX runs_owner ON app_runs(user_id, created_at DESC);
CREATE TABLE usage_ledger (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    run_id TEXT NOT NULL REFERENCES app_runs(id),
    provider TEXT NOT NULL,
    reserved_usd REAL NOT NULL,
    charged_usd REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    status TEXT NOT NULL DEFAULT 'reserved',
    created_at TEXT NOT NULL
);
CREATE INDEX usage_owner_date ON usage_ledger(user_id, created_at);
CREATE TABLE deliveries (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    run_id TEXT NOT NULL REFERENCES app_runs(id),
    fingerprint TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    message_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, fingerprint)
);
CREATE TABLE notified_jobs (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    signature TEXT NOT NULL,
    match REAL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id, job_id)
);
CREATE TABLE worker_state (id INTEGER PRIMARY KEY CHECK(id=1), heartbeat REAL NOT NULL);
