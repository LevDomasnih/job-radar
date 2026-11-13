-- Applications remain private and independent of provider/source state.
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
CREATE INDEX applications_owner_view ON applications(user_id,tracked,outcome,applied_on);
CREATE TABLE application_milestones (
    user_id TEXT NOT NULL,
    job_id INTEGER NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN ('applied','screening','interviewing','offer')),
    occurred_on TEXT,
    PRIMARY KEY(user_id,job_id,stage),
    FOREIGN KEY(user_id,job_id) REFERENCES applications(user_id,job_id)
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
CREATE INDEX application_events_owner ON application_events(user_id,job_id,id DESC);
-- Legacy Applied means an application exists; its actual date/score are unknown.
INSERT INTO applications(user_id,job_id,created_at,updated_at)
SELECT user_id,job_id,updated_at,updated_at FROM user_jobs WHERE state='applied';
INSERT INTO application_milestones(user_id,job_id,stage)
SELECT user_id,job_id,'applied' FROM applications;
