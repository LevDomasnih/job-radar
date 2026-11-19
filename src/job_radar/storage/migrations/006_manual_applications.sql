-- Applications have a private identity independent of public source vacancies.
CREATE TABLE applications_new (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id INTEGER REFERENCES jobs(id),
    manual_title TEXT NOT NULL DEFAULT '',
    manual_company TEXT NOT NULL DEFAULT '',
    manual_url TEXT NOT NULL DEFAULT '',
    url_key TEXT NOT NULL DEFAULT '',
    creation_key TEXT,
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
    UNIQUE(user_id,id),
    UNIQUE(user_id,job_id),
    UNIQUE(user_id,creation_key),
    CHECK(job_id IS NOT NULL OR (length(trim(manual_title)) BETWEEN 1 AND 300 AND length(trim(manual_company)) BETWEEN 1 AND 300)),
    CHECK(job_id IS NOT NULL OR (match_at_apply IS NULL AND evaluation_id IS NULL)),
    CHECK(outcome NOT IN ('offer_accepted','offer_declined') OR stage='offer'),
    CHECK(outcome IS NOT NULL OR closed_on IS NULL)
);

INSERT INTO applications_new(user_id,job_id,tracked,stage,applied_on,outcome,closed_on,closure_reason,next_action,follow_up_on,match_at_apply,evaluation_id,revision,created_at,updated_at)
SELECT user_id,job_id,tracked,stage,applied_on,outcome,closed_on,closure_reason,next_action,follow_up_on,match_at_apply,evaluation_id,revision,created_at,updated_at FROM applications ORDER BY user_id,job_id;

CREATE TABLE application_milestones_new (
    user_id TEXT NOT NULL,
    application_id INTEGER NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN ('applied','screening','interviewing','offer')),
    occurred_on TEXT,
    PRIMARY KEY(user_id,application_id,stage),
    FOREIGN KEY(user_id,application_id) REFERENCES applications_new(user_id,id)
);
-- Orphaned old history must fail NOT NULL and roll back, never disappear.
INSERT INTO application_milestones_new SELECT m.user_id,a.id,m.stage,m.occurred_on FROM application_milestones m LEFT JOIN applications_new a ON a.user_id=m.user_id AND a.job_id=m.job_id;

CREATE TABLE application_events_new (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL,
    application_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    stage TEXT NOT NULL,
    outcome TEXT,
    occurred_on TEXT,
    note TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL,
    FOREIGN KEY(user_id,application_id) REFERENCES applications_new(user_id,id)
);
INSERT INTO application_events_new SELECT e.id,e.user_id,a.id,e.action,e.stage,e.outcome,e.occurred_on,e.note,e.recorded_at FROM application_events e LEFT JOIN applications_new a ON a.user_id=e.user_id AND a.job_id=e.job_id;

DROP TABLE application_events;
DROP TABLE application_milestones;
DROP TABLE applications;
ALTER TABLE applications_new RENAME TO applications;
ALTER TABLE application_milestones_new RENAME TO application_milestones;
ALTER TABLE application_events_new RENAME TO application_events;
CREATE INDEX applications_owner_view ON applications(user_id,tracked,outcome,applied_on);
CREATE INDEX application_events_owner ON application_events(user_id,application_id,id DESC);
CREATE UNIQUE INDEX applications_manual_url ON applications(user_id,url_key) WHERE job_id IS NULL AND url_key!='';

CREATE TABLE telegram_track_drafts (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    bot_key TEXT NOT NULL,
    controller_id TEXT NOT NULL,
    binding_at REAL NOT NULL,
    nonce TEXT NOT NULL,
    step TEXT NOT NULL CHECK(step IN ('title','company','url','confirm')),
    data_json TEXT NOT NULL DEFAULT '{}',
    started_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
-- Existing bots must register the new command menu once after upgrade.
UPDATE telegram_bot_state SET initialized=0;
