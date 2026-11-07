CREATE TABLE searches (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    geography TEXT NOT NULL,
    config_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    source_job_id TEXT,
    public_slug TEXT NOT NULL UNIQUE,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    original_url TEXT,
    location TEXT,
    countries TEXT NOT NULL,
    regions TEXT NOT NULL,
    work_mode TEXT,
    seniority TEXT,
    category TEXT,
    employment_type TEXT,
    company_type TEXT,
    salary_min REAL,
    salary_max REAL,
    salary_currency TEXT,
    salary_period TEXT,
    salary_kind TEXT,
    posted_at TEXT,
    source_created_at TEXT,
    source_updated_at TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_updated_at TEXT NOT NULL,
    closed_at TEXT,
    raw_payload TEXT NOT NULL,
    content_hash TEXT NOT NULL
);
CREATE TABLE job_search_matches (
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    search_id TEXT NOT NULL REFERENCES searches(id),
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (job_id, search_id)
);
CREATE TABLE ingestion_runs (
    id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    search_id TEXT NOT NULL REFERENCES searches(id),
    config_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    api_requests INTEGER NOT NULL DEFAULT 0,
    records_retrieved INTEGER NOT NULL DEFAULT 0,
    new_records INTEGER NOT NULL DEFAULT 0,
    updated_records INTEGER NOT NULL DEFAULT 0,
    duplicate_records INTEGER NOT NULL DEFAULT 0,
    errors TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE ingestion_pages (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES ingestion_runs(id),
    params_json TEXT NOT NULL,
    meta_json TEXT NOT NULL,
    record_count INTEGER NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE job_classifications (
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    classifier_version TEXT NOT NULL,
    classified_at TEXT NOT NULL,
    role TEXT NOT NULL,
    specializations TEXT NOT NULL,
    geography TEXT NOT NULL,
    opportunity TEXT NOT NULL,
    relevance TEXT NOT NULL,
    reasons TEXT NOT NULL,
    evidence TEXT NOT NULL,
    score INTEGER NOT NULL,
    PRIMARY KEY (job_id, classifier_version)
);
CREATE INDEX matches_search ON job_search_matches(search_id);
CREATE INDEX runs_batch ON ingestion_runs(batch_id);
CREATE VIEW current_classifications AS
    SELECT c.* FROM job_classifications c WHERE rowid = (
        SELECT rowid FROM job_classifications newer WHERE newer.job_id = c.job_id
        ORDER BY classified_at DESC, rowid DESC LIMIT 1
    );
