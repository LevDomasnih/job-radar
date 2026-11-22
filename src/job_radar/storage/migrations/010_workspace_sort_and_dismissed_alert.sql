-- Remember Inbox sort order across views and allow dismissing the Overview run-failure banner per run.
ALTER TABLE workspace_state ADD COLUMN inbox_sort TEXT NOT NULL DEFAULT '';
ALTER TABLE workspace_state ADD COLUMN dismissed_failure_run_id TEXT;
