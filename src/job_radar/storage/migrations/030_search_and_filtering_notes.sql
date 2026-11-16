-- Existing profile context previously reached only evaluation. Keep that
-- meaning; do not silently send it to the new query generator.
UPDATE user_settings
SET settings_json=json_remove(json_set(settings_json,
    '$.filtering_notes', CASE WHEN json_type(settings_json,'$.filtering_notes')='text'
        THEN json_extract(settings_json,'$.filtering_notes')
        WHEN json_type(settings_json,'$.profile_notes')='text'
        THEN json_extract(settings_json,'$.profile_notes') ELSE '' END,
    '$.search_notes', CASE WHEN json_type(settings_json,'$.search_notes')='text'
        THEN json_extract(settings_json,'$.search_notes') ELSE '' END), '$.profile_notes')
WHERE json_valid(settings_json) AND (
    json_type(settings_json,'$.profile_notes') IS NOT NULL
    OR json_type(settings_json,'$.filtering_notes') IS NOT 'text'
    OR json_type(settings_json,'$.search_notes') IS NOT 'text');
