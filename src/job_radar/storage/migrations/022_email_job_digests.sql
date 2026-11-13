-- Email is opt-in. Do not modify settings or enqueue historical notifications.
CREATE UNIQUE INDEX app_runs_identity_owner ON app_runs(id,user_id);
CREATE TABLE email_deliveries (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    run_id TEXT NOT NULL,
    recipient TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK(status IN ('queued','sending','sent','failed','uncertain','cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id,run_id),
    FOREIGN KEY(run_id,user_id) REFERENCES app_runs(id,user_id)
);
CREATE INDEX email_deliveries_due ON email_deliveries(status,next_attempt_at,created_at);
CREATE INDEX email_deliveries_owner ON email_deliveries(user_id,created_at);
CREATE TABLE email_notified_jobs (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    signature TEXT NOT NULL,
    match REAL NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id,job_id,signature)
);
