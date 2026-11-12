CREATE TABLE session_devices (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    created_at REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    authenticated_at REAL NOT NULL,
    absolute_expires_at REAL NOT NULL,
    idle_seconds INTEGER NOT NULL,
    trusted INTEGER NOT NULL DEFAULT 0,
    label TEXT NOT NULL DEFAULT 'Browser'
);
ALTER TABLE sessions ADD COLUMN device_id TEXT REFERENCES session_devices(id) ON DELETE CASCADE;
ALTER TABLE sessions ADD COLUMN rotated_at REAL NOT NULL DEFAULT 0;
ALTER TABLE sessions ADD COLUMN successor_hash TEXT;
INSERT INTO session_devices (id,user_id,created_at,last_seen_at,authenticated_at,absolute_expires_at,idle_seconds,label)
    SELECT token_hash,user_id,MIN(unixepoch(),expires_at-604800),unixepoch(),0,expires_at,604800,'Existing sign-in' FROM sessions;
UPDATE sessions SET device_id=token_hash;
CREATE INDEX session_device_tokens ON sessions(device_id);
CREATE INDEX session_device_owner ON session_devices(user_id);
CREATE TABLE workspace_state (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    inbox_query TEXT NOT NULL DEFAULT '',
    setup_complete INTEGER NOT NULL DEFAULT 1
);
INSERT INTO workspace_state (user_id) SELECT id FROM users;
CREATE TABLE bootstrap_invitations (
    token_hash TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    expires_at REAL NOT NULL,
    used_at TEXT
);
CREATE TABLE connection_checks (
    user_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    secret_updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    PRIMARY KEY(user_id,kind)
);
CREATE TABLE telegram_links (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    bot_key TEXT NOT NULL,
    code_hash TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
