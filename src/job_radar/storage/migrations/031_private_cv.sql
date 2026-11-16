CREATE TABLE user_cvs (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    filename TEXT NOT NULL,
    size INTEGER NOT NULL CHECK(size>0 AND size<=5242880),
    revision TEXT NOT NULL,
    file_ciphertext TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE cv_upload_attempts (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    created_at REAL NOT NULL
);
CREATE INDEX cv_upload_attempts_owner ON cv_upload_attempts(user_id,created_at);
