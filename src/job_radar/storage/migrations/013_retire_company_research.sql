-- Remove live controls, preserving all historical snapshots, evidence and bills.
UPDATE user_settings SET settings_json = json_remove(settings_json,
    '$.company_research_enabled', '$.company_research_model', '$.company_research_sources',
    '$.company_research_limit', '$.company_research_budget', '$.company_monthly_budget',
    '$.company_refresh_days')
WHERE json_type(settings_json,'$.company_research_enabled') IS NOT NULL
   OR json_type(settings_json,'$.company_research_model') IS NOT NULL
   OR json_type(settings_json,'$.company_research_sources') IS NOT NULL
   OR json_type(settings_json,'$.company_research_limit') IS NOT NULL
   OR json_type(settings_json,'$.company_research_budget') IS NOT NULL
   OR json_type(settings_json,'$.company_monthly_budget') IS NOT NULL
   OR json_type(settings_json,'$.company_refresh_days') IS NOT NULL;

-- Old queued actions cannot make requests after an upgrade. Completed/active
-- history is unchanged; the exclusive worker handles interrupted active runs.
UPDATE app_runs SET status='cancelled', ended_at=strftime('%Y-%m-%dT%H:%M:%f+00:00','now'),
    error='Company research has been retired; no request was made.'
WHERE mode='company_research' AND status='queued';
