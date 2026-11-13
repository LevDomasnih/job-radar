-- Remove only the retired live preference; preserve raw historical run/evaluation
-- configurations, personal criteria/weights, overrides, credentials and ledgers.
UPDATE user_settings
SET settings_json = json_remove(settings_json, '$.salary_max')
WHERE json_type(settings_json, '$.salary_max') IS NOT NULL;
