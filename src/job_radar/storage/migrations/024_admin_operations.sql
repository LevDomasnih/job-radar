-- Existing user preferences/history are preserved. No schedule is activated.
ALTER TABLE pipeline_schedules ADD COLUMN admin_paused INTEGER NOT NULL DEFAULT 0 CHECK(admin_paused IN (0,1));
CREATE TABLE admin_operation_events (
    id INTEGER PRIMARY KEY,
    actor_id TEXT NOT NULL REFERENCES users(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    run_id TEXT REFERENCES app_runs(id),
    created_at TEXT NOT NULL
);
CREATE INDEX admin_operation_owner ON admin_operation_events(user_id,id);
