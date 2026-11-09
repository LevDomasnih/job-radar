-- Source employer names and public researched facts; legacy evidence stays private.
CREATE TABLE companies (
    id INTEGER PRIMARY KEY,
    source_name TEXT NOT NULL UNIQUE,
    website TEXT,
    parent_id INTEGER REFERENCES companies(id),
    identity_status TEXT NOT NULL DEFAULT 'unverified',
    researched_at TEXT,
    updated_at TEXT NOT NULL
);
INSERT INTO companies (source_name,updated_at)
    SELECT company,MIN(first_seen_at) FROM jobs GROUP BY company;
CREATE TABLE company_aliases (
    source_name TEXT PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id)
);
CREATE TABLE company_products (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    owner_id TEXT REFERENCES users(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    labels_json TEXT NOT NULL DEFAULT '[]',
    source_url TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE company_observations (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    owner_id TEXT REFERENCES users(id),
    field TEXT NOT NULL,
    text TEXT NOT NULL,
    value REAL,
    scale REAL,
    unit TEXT NOT NULL DEFAULT '',
    review_count INTEGER,
    scope TEXT NOT NULL DEFAULT '',
    as_of TEXT,
    source_url TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX company_observations_visible ON company_observations(company_id,owner_id,active);
CREATE INDEX company_products_visible ON company_products(company_id,owner_id,active);
CREATE TABLE company_job_links (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    product_id INTEGER REFERENCES company_products(id),
    PRIMARY KEY(user_id,job_id)
);
ALTER TABLE app_runs ADD COLUMN target_company_id INTEGER REFERENCES companies(id);
CREATE TABLE company_research_attempts (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    run_id TEXT NOT NULL REFERENCES app_runs(id),
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    error TEXT,
    observations INTEGER NOT NULL DEFAULT 0,
    products INTEGER NOT NULL DEFAULT 0,
    UNIQUE(company_id,run_id)
);
CREATE INDEX company_research_owner ON company_research_attempts(user_id,company_id,id);
