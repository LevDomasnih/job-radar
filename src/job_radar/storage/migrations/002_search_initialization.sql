-- Track an explicit plan choice separately from the initial default queries.
ALTER TABLE workspace_state ADD COLUMN search_initialized INTEGER NOT NULL DEFAULT 0 CHECK(search_initialized IN (0,1));

-- Preserve existing custom plans and plans already used for collection.
INSERT INTO workspace_state(user_id,search_initialized)
SELECT u.user_id,1 FROM user_settings u
WHERE json_extract(u.settings_json,'$.searches') != json('[{"name": "Backend engineering", "enabled": true, "query": "backend OR software", "fields": "title", "geography": "anywhere", "country": "DE", "region": "eu", "seniority": [], "include_unspecified": true, "work_mode": [], "categories": [], "countries": [], "cities": [], "regions": [], "employment_types": [], "posting_languages": []}]')
    OR EXISTS (SELECT 1 FROM app_runs r WHERE r.user_id=u.user_id AND r.mode IN ('collect','pipeline'))

ON CONFLICT(user_id) DO UPDATE SET search_initialized=1;
