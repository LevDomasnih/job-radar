-- Registration starts without a password. SMTP payloads contain encrypted
-- bearer tokens; authentication checks use only their hashes.
CREATE TABLE email_verifications (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    token_ciphertext TEXT,
    requested_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    used_at TEXT,
    invalidated_at TEXT,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK(status IN ('queued','sending','sent','failed','uncertain','cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX email_verifications_due ON email_verifications(status,next_attempt_at,requested_at);
CREATE INDEX email_verifications_owner ON email_verifications(user_id,requested_at);
