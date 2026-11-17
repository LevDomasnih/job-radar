-- Pre-launch baseline. Historical migrations are retained in Git.
-- Identity, billing, retries and independent channel checkpoints remain separate.

CREATE TABLE account_deletions (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    requested_at TEXT NOT NULL
);

CREATE TABLE admin_operation_events (
    id INTEGER PRIMARY KEY,
    actor_id TEXT NOT NULL REFERENCES users(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    run_id TEXT REFERENCES app_runs(id),
    created_at TEXT NOT NULL
);

CREATE TABLE ai_attempts (
    ledger_id INTEGER PRIMARY KEY REFERENCES usage_ledger(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    stage TEXT NOT NULL CHECK(stage IN ('jev','text')),
    semantic_key TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE app_runs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    settings_json TEXT NOT NULL,
    target_job_id INTEGER REFERENCES jobs(id),
    created_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT,
    heartbeat REAL,
    progress_json TEXT NOT NULL DEFAULT '{}',
    error TEXT,
    retry_delivery_id INTEGER REFERENCES deliveries(id),
    retry_ai INTEGER NOT NULL DEFAULT 0 CHECK(retry_ai IN (0,1))
);

CREATE TABLE application_events (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL,
    job_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    stage TEXT NOT NULL,
    outcome TEXT,
    occurred_on TEXT,
    note TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL,
    FOREIGN KEY(user_id,job_id) REFERENCES applications(user_id,job_id)
);

CREATE TABLE application_milestones (
    user_id TEXT NOT NULL,
    job_id INTEGER NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN ('applied','screening','interviewing','offer')),
    occurred_on TEXT,
    PRIMARY KEY(user_id,job_id,stage),
    FOREIGN KEY(user_id,job_id) REFERENCES applications(user_id,job_id)
);

CREATE TABLE applications (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    tracked INTEGER NOT NULL DEFAULT 1 CHECK(tracked IN (0,1)),
    stage TEXT NOT NULL DEFAULT 'applied' CHECK(stage IN ('applied','screening','interviewing','offer')),
    applied_on TEXT,
    outcome TEXT CHECK(outcome IN ('rejected','ghosted','withdrawn','offer_accepted','offer_declined')),
    closed_on TEXT,
    closure_reason TEXT NOT NULL DEFAULT '',
    next_action TEXT NOT NULL DEFAULT '',
    follow_up_on TEXT,
    match_at_apply REAL CHECK(match_at_apply BETWEEN 0 AND 10),
    evaluation_id INTEGER REFERENCES evaluations(id) ON DELETE SET NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id,job_id),
    CHECK(outcome NOT IN ('offer_accepted','offer_declined') OR stage='offer'),
    CHECK(outcome IS NOT NULL OR closed_on IS NULL)
);

CREATE TABLE approval_emails (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE REFERENCES users(id),
    recipient TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','sending','sent','failed','uncertain','cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE bootstrap_invitations (
    token_hash TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    expires_at REAL NOT NULL,
    used_at TEXT
);

CREATE TABLE companies (
    id INTEGER PRIMARY KEY,
    source_name TEXT NOT NULL UNIQUE,
    updated_at TEXT NOT NULL
);

CREATE TABLE company_notes (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    text TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE connection_checks (
    user_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    secret_updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    PRIMARY KEY(user_id,kind)
);

CREATE TABLE cv_upload_attempts (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    created_at REAL NOT NULL
);

CREATE TABLE deliveries (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    run_id TEXT NOT NULL REFERENCES app_runs(id),
    fingerprint TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    message_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, fingerprint)
);

CREATE TABLE discovery_cursors (
    user_id TEXT NOT NULL REFERENCES users(id),
    query_key TEXT NOT NULL,
    next_offset INTEGER NOT NULL CHECK(next_offset BETWEEN 0 AND 10000),
    turn INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id,query_key)
);

CREATE TABLE email_deliveries (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    run_id TEXT NOT NULL,
    recipient TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','sending','sent','failed','uncertain','cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id,run_id),
    FOREIGN KEY(run_id,user_id) REFERENCES app_runs(id,user_id)
);

CREATE TABLE email_notified_jobs (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    signature TEXT NOT NULL,
    match REAL NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id,job_id,signature)
);

CREATE TABLE email_opt_outs (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    recipient TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE email_verifications (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    token_ciphertext TEXT,
    requested_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    used_at TEXT,
    invalidated_at TEXT,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','sending','sent','failed','uncertain','cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE evaluations (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    evaluation_key TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    result_json TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    run_id TEXT REFERENCES app_runs(id),
    created_at TEXT NOT NULL,
    UNIQUE(user_id, job_id, evaluation_key)
);

CREATE TABLE google_identities (
    subject TEXT PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE REFERENCES users(id),
    email TEXT NOT NULL,
    linked_at TEXT NOT NULL
);

CREATE TABLE ingestion_pages (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES ingestion_runs(id),
    params_json TEXT NOT NULL,
    meta_json TEXT NOT NULL,
    record_count INTEGER NOT NULL,
    fetched_at TEXT NOT NULL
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
    errors TEXT NOT NULL DEFAULT '[]',
    app_run_id TEXT REFERENCES app_runs(id),
    coverage_json TEXT NOT NULL DEFAULT '[]'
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

CREATE TABLE job_search_matches (
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    search_id TEXT NOT NULL REFERENCES searches(id),
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (job_id, search_id)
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

CREATE TABLE login_attempts (
    key TEXT PRIMARY KEY,
    failures INTEGER NOT NULL,
    reset_at REAL NOT NULL
);

CREATE TABLE mail_state (
    id INTEGER PRIMARY KEY CHECK(id=1),
    status TEXT NOT NULL CHECK(status IN ('ready','unconfigured','invalid')),
    heartbeat REAL NOT NULL
);

CREATE TABLE notified_jobs (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    signature TEXT NOT NULL,
    match REAL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id, job_id)
);

CREATE TABLE oauth_transactions (
    state_hash TEXT PRIMARY KEY,
    browser_hash TEXT NOT NULL,
    nonce_hash TEXT NOT NULL,
    verifier TEXT NOT NULL,
    client_hash TEXT NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('signin','link','confirm')),
    user_id TEXT REFERENCES users(id),
    device_id TEXT,
    next_url TEXT NOT NULL,
    trusted INTEGER NOT NULL DEFAULT 0,
    invite_hash TEXT,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);

CREATE TABLE password_resets (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    token_ciphertext TEXT,
    requested_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    password_version TEXT NOT NULL,
    used_at TEXT,
    invalidated_at TEXT,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','sending','sent','failed','uncertain','cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE pipeline_schedules (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
    interval_days INTEGER NOT NULL DEFAULT 1 CHECK(interval_days BETWEEN 1 AND 365),
    next_run_at REAL,
    retry_after REAL NOT NULL DEFAULT 0,
    last_run_id TEXT,
    blocked_reason TEXT,
    updated_at TEXT NOT NULL,
    admin_paused INTEGER NOT NULL DEFAULT 0 CHECK(admin_paused IN (0,1)),
    FOREIGN KEY(last_run_id,user_id) REFERENCES app_runs(id,user_id)
);

CREATE TABLE run_results (
    run_id TEXT NOT NULL REFERENCES app_runs(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    snapshot_json TEXT NOT NULL,
    PRIMARY KEY (run_id, job_id)
);

CREATE TABLE search_presets (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL COLLATE NOCASE,
    searches_json TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id,name)
);

CREATE TABLE search_suggestions (
    run_id TEXT PRIMARY KEY REFERENCES app_runs(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    request_key TEXT NOT NULL,
    profile_hash TEXT NOT NULL,
    plan_version TEXT NOT NULL,
    result_json TEXT,
    preview_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE(user_id, request_key)
);

CREATE TABLE searches (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    geography TEXT NOT NULL,
    config_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    owner_id TEXT REFERENCES users(id)
);

CREATE TABLE session_devices (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    created_at REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    authenticated_at REAL NOT NULL,
    absolute_expires_at REAL NOT NULL,
    idle_seconds INTEGER NOT NULL,
    trusted INTEGER NOT NULL DEFAULT 0,
    label TEXT NOT NULL DEFAULT 'Browser'
);

CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    csrf TEXT NOT NULL,
    expires_at REAL NOT NULL,
    device_id TEXT REFERENCES session_devices(id) ON DELETE CASCADE,
    rotated_at REAL NOT NULL DEFAULT 0,
    successor_hash TEXT
);

CREATE TABLE telegram_bot_state (
    bot_key TEXT PRIMARY KEY,
    bot_id INTEGER,
    username TEXT,
    next_update INTEGER NOT NULL DEFAULT 0,
    initialized INTEGER NOT NULL DEFAULT 0,
    last_poll REAL,
    error TEXT,
    next_attempt REAL NOT NULL DEFAULT 0
);

CREATE TABLE telegram_command_accounts (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    bot_key TEXT NOT NULL,
    controller_id TEXT NOT NULL,
    activated_at REAL NOT NULL,
    error TEXT
);

CREATE TABLE telegram_command_updates (
    bot_key TEXT NOT NULL REFERENCES telegram_bot_state(bot_key),
    update_id INTEGER NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    command TEXT NOT NULL,
    received_at REAL NOT NULL,
    run_id TEXT REFERENCES app_runs(id),
    reply_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    message_id TEXT,
    PRIMARY KEY (bot_key, update_id)
);

CREATE TABLE telegram_links (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    bot_key TEXT NOT NULL,
    code_hash TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);

CREATE TABLE usage_ledger (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    run_id TEXT NOT NULL REFERENCES app_runs(id),
    provider TEXT NOT NULL,
    reserved_usd REAL NOT NULL,
    charged_usd REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    status TEXT NOT NULL DEFAULT 'reserved',
    created_at TEXT NOT NULL,
    diagnostics_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE user_cvs (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    filename TEXT NOT NULL,
    size INTEGER NOT NULL CHECK(size>0 AND size<=5242880),
    revision TEXT NOT NULL,
    file_ciphertext TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE user_discoveries (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    discovered_at TEXT NOT NULL,
    PRIMARY KEY(user_id,job_id)
);

CREATE TABLE user_jobs (
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    state TEXT NOT NULL DEFAULT 'new',
    notes TEXT NOT NULL DEFAULT '',
    labels_json TEXT NOT NULL DEFAULT '[]',
    overrides_json TEXT NOT NULL DEFAULT '{}',
    snoozed_until TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id, job_id)
);

CREATE TABLE user_secrets (
    user_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    ciphertext TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id, kind)
);

CREATE TABLE user_settings (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    settings_json TEXT NOT NULL CHECK(json_valid(settings_json)),
    updated_at TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision > 0)
);

CREATE TABLE users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    approval_status TEXT NOT NULL DEFAULT 'approved' CHECK(approval_status IN ('pending','approved','disabled')),
    password_enabled INTEGER NOT NULL DEFAULT 1,
    email_verified_at TEXT
);

CREATE TABLE worker_state (
    id INTEGER PRIMARY KEY CHECK(id=1),
    heartbeat REAL NOT NULL
);

CREATE TABLE workspace_state (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    inbox_query TEXT NOT NULL DEFAULT '',
    setup_complete INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX admin_operation_owner ON admin_operation_events(user_id,id);

CREATE INDEX ai_attempts_owner_key ON ai_attempts(user_id,job_id,stage,semantic_key,ledger_id);

CREATE UNIQUE INDEX app_runs_identity_owner ON app_runs(id,user_id);

CREATE INDEX application_events_owner ON application_events(user_id,job_id,id DESC);

CREATE INDEX applications_owner_view ON applications(user_id,tracked,outcome,applied_on);

CREATE INDEX approval_emails_due ON approval_emails(status,next_attempt_at,id);

CREATE INDEX company_notes_owner ON company_notes(user_id, company_id, updated_at DESC, id DESC);

CREATE INDEX cv_upload_attempts_owner ON cv_upload_attempts(user_id,created_at);

CREATE INDEX email_deliveries_due ON email_deliveries(status,next_attempt_at,created_at);

CREATE INDEX email_deliveries_owner ON email_deliveries(user_id,created_at);

CREATE INDEX email_verifications_due ON email_verifications(status,next_attempt_at,requested_at);

CREATE INDEX email_verifications_owner ON email_verifications(user_id,requested_at);

CREATE INDEX evaluations_owner_job ON evaluations(user_id, job_id, id DESC);

CREATE INDEX ingestion_app_run ON ingestion_runs(app_run_id);

CREATE INDEX matches_search ON job_search_matches(search_id);

CREATE INDEX oauth_expiry ON oauth_transactions(expires_at);

CREATE INDEX password_resets_due ON password_resets(status,next_attempt_at,requested_at);

CREATE INDEX password_resets_owner ON password_resets(user_id,requested_at);

CREATE INDEX pipeline_schedules_due ON pipeline_schedules(enabled,next_run_at,retry_after);

CREATE INDEX runs_batch ON ingestion_runs(batch_id);

CREATE INDEX runs_owner ON app_runs(user_id, created_at DESC);

CREATE INDEX search_presets_owner ON search_presets(user_id,name);

CREATE INDEX search_suggestions_owner ON search_suggestions(user_id);

CREATE INDEX searches_owner ON searches(owner_id);

CREATE INDEX session_device_owner ON session_devices(user_id);

CREATE INDEX session_device_tokens ON sessions(device_id);

CREATE INDEX telegram_commands_owner ON telegram_command_updates(user_id, received_at DESC);

CREATE INDEX usage_owner_date ON usage_ledger(user_id, created_at);

CREATE INDEX users_approval ON users(approval_status,created_at);

CREATE VIEW current_classifications AS
    SELECT c.* FROM job_classifications c WHERE rowid = (
        SELECT rowid FROM job_classifications newer WHERE newer.job_id = c.job_id
        ORDER BY classified_at DESC, rowid DESC LIMIT 1
    );
