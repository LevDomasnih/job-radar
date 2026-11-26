-- Manual applications keep notes private, without creating public source identities.
CREATE TABLE manual_company_notes (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(user_id,id)
);
CREATE TABLE manual_position_notes (
    user_id TEXT NOT NULL,
    application_id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id,application_id),
    FOREIGN KEY(user_id,application_id) REFERENCES applications(user_id,id) ON DELETE CASCADE,
    FOREIGN KEY(user_id,company_id) REFERENCES manual_company_notes(user_id,id)
);
CREATE INDEX manual_position_notes_company ON manual_position_notes(user_id,company_id);
-- Each existing manual application starts with its own company note identity.
-- Similar names never merge private notes automatically.
INSERT INTO manual_company_notes(id,user_id,name,updated_at)
    SELECT id,user_id,manual_company,updated_at FROM applications WHERE job_id IS NULL;
INSERT INTO manual_position_notes(user_id,application_id,company_id,updated_at)
    SELECT user_id,id,id,updated_at FROM applications WHERE job_id IS NULL;

CREATE TABLE note_versions_new (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    scope TEXT NOT NULL CHECK(scope IN ('position','company','manual_position','manual_company')),
    target_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
INSERT INTO note_versions_new SELECT * FROM note_versions;
DROP TABLE note_versions;
ALTER TABLE note_versions_new RENAME TO note_versions;
CREATE INDEX idx_note_versions_owner_target ON note_versions(user_id,scope,target_id,id DESC);
