-- Normal invitations remain archived; no invitation grants workspace access.
-- Approval and its single notification intent commit together.
CREATE TABLE approval_emails (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE REFERENCES users(id),
    recipient TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK(status IN ('queued','sending','sent','failed','uncertain','cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX approval_emails_due ON approval_emails(status,next_attempt_at,id);
CREATE TABLE mail_state (
    id INTEGER PRIMARY KEY CHECK(id=1),
    status TEXT NOT NULL CHECK(status IN ('ready','unconfigured','invalid')),
    heartbeat REAL NOT NULL
);
