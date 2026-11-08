-- Normalize current preferences and pending work. Completed run/configuration
-- history, encrypted credentials and assessments remain untouched.
UPDATE user_settings
SET settings_json = json_remove(
    json_set(settings_json, '$.screening',
        CASE WHEN json_extract(settings_json, '$.screening') = 'gemini'
             THEN 'llm' ELSE COALESCE(json_extract(settings_json, '$.screening'), 'rules') END),
    '$.ai_provider', '$.jev_model', '$.gemini_model');

UPDATE app_runs
SET settings_json = json_remove(
    json_set(settings_json, '$.screening',
        CASE WHEN json_extract(settings_json, '$.screening') = 'gemini'
             THEN 'llm' ELSE COALESCE(json_extract(settings_json, '$.screening'), 'rules') END),
    '$.ai_provider', '$.jev_model', '$.gemini_model')
WHERE status = 'queued';
