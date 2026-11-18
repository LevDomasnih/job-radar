-- Earlier initialization inferred acceptance of the stock query from run history.
-- Require an explicit choice for that automatically supplied plan. Retain the
-- original settings, queries and frozen runs; custom plans remain initialized.
UPDATE workspace_state SET search_initialized=0
WHERE user_id IN (
    SELECT user_id FROM user_settings
    WHERE json_extract(settings_json,'$.searches') = json('[{"name": "Backend engineering", "enabled": true, "query": "backend OR software", "fields": "title", "geography": "anywhere", "country": "DE", "region": "eu", "seniority": [], "include_unspecified": true, "work_mode": [], "categories": [], "countries": [], "cities": [], "regions": [], "employment_types": [], "posting_languages": []}]')
);
