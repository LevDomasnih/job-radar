CREATE TABLE telegram_bot_state (
    bot_key TEXT PRIMARY KEY,
    bot_id INTEGER,
    username TEXT,
    next_update INTEGER NOT NULL DEFAULT 0,
    initialized INTEGER NOT NULL DEFAULT 0,
    last_poll REAL,
    error TEXT,
    next_attempt REAL NOT NULL DEFAULT 0
);
CREATE TABLE telegram_command_accounts (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    bot_key TEXT NOT NULL,
    controller_id TEXT NOT NULL,
    activated_at REAL NOT NULL,
    error TEXT
);
CREATE TABLE telegram_command_updates (
    bot_key TEXT NOT NULL REFERENCES telegram_bot_state(bot_key),
    update_id INTEGER NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    command TEXT NOT NULL,
    received_at REAL NOT NULL,
    run_id TEXT REFERENCES app_runs(id),
    reply_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    message_id TEXT,
    PRIMARY KEY (bot_key, update_id)
);
CREATE INDEX telegram_commands_owner ON telegram_command_updates(user_id, received_at DESC);
