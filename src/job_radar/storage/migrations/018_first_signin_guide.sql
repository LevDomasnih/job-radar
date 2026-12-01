ALTER TABLE workspace_state ADD COLUMN first_signin_seen INTEGER NOT NULL DEFAULT 0 CHECK(first_signin_seen IN (0,1));

INSERT INTO workspace_state (user_id, first_signin_seen)
SELECT id, 1 FROM users
WHERE EXISTS (SELECT 1 FROM session_devices d WHERE d.user_id = users.id)
   OR EXISTS (SELECT 1 FROM app_runs r WHERE r.user_id = users.id)
ON CONFLICT(user_id) DO UPDATE SET first_signin_seen = 1;

UPDATE workspace_state
SET first_signin_seen = 1
WHERE setup_complete = 1 OR search_initialized = 1;
