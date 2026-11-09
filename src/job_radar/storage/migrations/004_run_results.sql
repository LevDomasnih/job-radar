-- Run snapshots include cache hits and notification-only selections, independently
-- of the original evaluation's run_id. Historical account data is not rewritten.
CREATE TABLE run_results (
    run_id TEXT NOT NULL REFERENCES app_runs(id),
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    snapshot_json TEXT NOT NULL,
    PRIMARY KEY (run_id, job_id)
);
ALTER TABLE app_runs ADD COLUMN retry_delivery_id INTEGER REFERENCES deliveries(id);
