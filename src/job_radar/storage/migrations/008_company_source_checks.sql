-- Shared lookup outcomes contain no requesting account, run, settings or bills.
CREATE TABLE company_source_checks (
    company_id INTEGER NOT NULL REFERENCES companies(id),
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    profile_url TEXT,
    checked_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    version TEXT NOT NULL,
    website TEXT,
    PRIMARY KEY(company_id,source)
);
ALTER TABLE company_research_attempts ADD COLUMN sources_json TEXT NOT NULL DEFAULT '{}';
