-- Owner-private notes scoped to a specific application record.
CREATE TABLE application_notes (
    user_id TEXT NOT NULL,
    application_id INTEGER NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id,application_id),
    FOREIGN KEY(user_id,application_id) REFERENCES applications(user_id,id) ON DELETE CASCADE
);

CREATE TABLE note_versions_new (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    scope TEXT NOT NULL CHECK(scope IN ('position','company','manual_position','manual_company','application')),
    target_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
INSERT INTO note_versions_new SELECT * FROM note_versions;
DROP TABLE note_versions;
ALTER TABLE note_versions_new RENAME TO note_versions;
CREATE INDEX idx_note_versions_owner_target ON note_versions(user_id,scope,target_id,id DESC);
