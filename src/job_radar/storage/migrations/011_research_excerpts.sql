-- Unverified search excerpts are private to their requesting account. They are
-- not company evidence and never enter another account's evaluation context.
CREATE TABLE research_excerpts (
    user_id TEXT NOT NULL REFERENCES users(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    scope TEXT NOT NULL CHECK(scope IN ('official','ratings')),
    cache_key TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES app_runs(id),
    excerpts_json TEXT NOT NULL,
    search_count INTEGER NOT NULL CHECK(search_count > 0),
    expires_at TEXT NOT NULL,
    PRIMARY KEY(user_id,company_id,scope)
);
