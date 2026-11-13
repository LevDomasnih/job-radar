-- No automatic work or mail is enabled for existing accounts.
CREATE TABLE pipeline_schedules (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
    interval_days INTEGER NOT NULL DEFAULT 1 CHECK(interval_days BETWEEN 1 AND 365),
    next_run_at REAL,
    retry_after REAL NOT NULL DEFAULT 0,
    last_run_id TEXT,
    blocked_reason TEXT,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(last_run_id,user_id) REFERENCES app_runs(id,user_id)
);
CREATE INDEX pipeline_schedules_due ON pipeline_schedules(enabled,next_run_at,retry_after);
CREATE TABLE email_opt_outs (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    recipient TEXT NOT NULL,
    created_at TEXT NOT NULL
);
