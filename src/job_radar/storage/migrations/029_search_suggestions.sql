-- Manual suggestions share worker admission, cancellation and cost accounting.
-- Neither migration nor completion changes the active discovery setup.
CREATE TABLE search_suggestions (
    run_id TEXT PRIMARY KEY REFERENCES app_runs(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    request_key TEXT NOT NULL,
    profile_hash TEXT NOT NULL,
    plan_version TEXT NOT NULL,
    result_json TEXT,
    preview_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE(user_id, request_key)
);
CREATE INDEX search_suggestions_owner ON search_suggestions(user_id);
