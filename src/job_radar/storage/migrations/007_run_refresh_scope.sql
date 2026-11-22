-- Explicit refresh scope for evaluate runs; routine runs keep NULL.
ALTER TABLE app_runs ADD COLUMN refresh_scope TEXT CHECK(refresh_scope IS NULL OR refresh_scope IN ('old_settings', 'posting_updated'));
