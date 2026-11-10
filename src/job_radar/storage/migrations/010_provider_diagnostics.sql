-- Content-free diagnostics follow the existing private billing ownership.
ALTER TABLE usage_ledger ADD COLUMN diagnostics_json TEXT NOT NULL DEFAULT '{}';
