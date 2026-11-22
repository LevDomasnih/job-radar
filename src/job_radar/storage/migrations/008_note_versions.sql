-- Version history for owner-private position and company notes.
CREATE TABLE note_versions (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    scope TEXT NOT NULL CHECK(scope IN ('position', 'company')),
    target_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_note_versions_owner_target ON note_versions(user_id, scope, target_id, id DESC);
