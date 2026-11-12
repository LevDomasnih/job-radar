ALTER TABLE users ADD COLUMN approval_status TEXT NOT NULL DEFAULT 'approved' CHECK(approval_status IN ('pending','approved','disabled'));
ALTER TABLE users ADD COLUMN password_enabled INTEGER NOT NULL DEFAULT 1;
ALTER TABLE users ADD COLUMN email_verified_at TEXT;
UPDATE users SET approval_status='disabled' WHERE active=0;
CREATE TABLE google_identities (
    subject TEXT PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE REFERENCES users(id),
    email TEXT NOT NULL,
    linked_at TEXT NOT NULL
);
CREATE TABLE oauth_transactions (
    state_hash TEXT PRIMARY KEY,
    browser_hash TEXT NOT NULL,
    nonce_hash TEXT NOT NULL,
    verifier TEXT NOT NULL,
    client_hash TEXT NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('signin','link','confirm')),
    user_id TEXT REFERENCES users(id),
    device_id TEXT,
    next_url TEXT NOT NULL,
    trusted INTEGER NOT NULL DEFAULT 0,
    invite_hash TEXT,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE INDEX oauth_expiry ON oauth_transactions(expires_at);
CREATE INDEX users_approval ON users(approval_status,created_at);
