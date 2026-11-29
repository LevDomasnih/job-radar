CREATE TABLE IF NOT EXISTS app_secrets (
  kind TEXT PRIMARY KEY,
  ciphertext TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
