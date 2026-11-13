-- Remove only retired automatic criteria from current preferences. Keep the
-- order, rubrics/weights of all remaining criteria and all raw historical data.
-- Queued run configurations remain audit snapshots; the Settings reader strips
-- these IDs before execution. No requests, runs or deliveries are created here.
UPDATE user_settings
SET settings_json = json_set(settings_json, '$.criteria', json((
    SELECT json_group_array(json(value)) FROM json_each(user_settings.settings_json, '$.criteria')
    WHERE json_extract(value, '$.id') NOT IN
        ('company_engineering','company_career','company_compensation','company_prestige','career_growth')
)))
WHERE json_type(settings_json, '$.criteria') = 'array'
AND EXISTS (
    SELECT 1 FROM json_each(user_settings.settings_json, '$.criteria')
    WHERE json_extract(value, '$.id') IN
        ('company_engineering','company_career','company_compensation','company_prestige','career_growth')
);
