-- Forward-only performance indexes for ~100+ simultaneous users on SQLite.
-- Eliminates quadratic companies x jobs scans, full-table session expiry scans,
-- and temp B-trees across hot workspace, queue, ledger, run, and bot queries.

CREATE INDEX IF NOT EXISTS jobs_company
    ON jobs(company);

CREATE INDEX IF NOT EXISTS sessions_expiry
    ON sessions(expires_at);

CREATE INDEX IF NOT EXISTS usage_owner_run
    ON usage_ledger(user_id, run_id);

CREATE INDEX IF NOT EXISTS evaluations_owner_created
    ON evaluations(user_id, created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS deliveries_owner_run
    ON deliveries(user_id, run_id);

CREATE INDEX IF NOT EXISTS app_runs_owner_active
    ON app_runs(user_id, created_at DESC)
    WHERE status IN ('queued', 'running', 'cancel_requested');

CREATE INDEX IF NOT EXISTS app_runs_claim_v2
    ON app_runs(status, priority, created_at, not_before)
    WHERE status = 'queued';

CREATE INDEX IF NOT EXISTS app_runs_created
    ON app_runs(created_at DESC);

CREATE INDEX IF NOT EXISTS telegram_updates_queued
    ON telegram_command_updates(bot_key, update_id)
    WHERE status = 'queued';

CREATE INDEX IF NOT EXISTS login_attempts_reset
    ON login_attempts(reset_at);

CREATE INDEX IF NOT EXISTS run_results_job
    ON run_results(job_id);
