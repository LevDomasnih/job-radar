-- Additive. Existing searches, accounts, settings and historical runs are unchanged.
ALTER TABLE searches ADD COLUMN owner_id TEXT REFERENCES users(id);
CREATE INDEX searches_owner ON searches(owner_id);
CREATE TABLE user_discoveries (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    discovered_at TEXT NOT NULL,
    PRIMARY KEY(user_id,job_id)
);
CREATE TABLE password_resets (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    token_ciphertext TEXT,
    requested_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    password_version TEXT NOT NULL,
    used_at TEXT,
    invalidated_at TEXT,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','sending','sent','failed','uncertain','cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX password_resets_owner ON password_resets(user_id,requested_at);
CREATE INDEX password_resets_due ON password_resets(status,next_attempt_at,requested_at);
CREATE TABLE account_deletions (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    requested_at TEXT NOT NULL
);
