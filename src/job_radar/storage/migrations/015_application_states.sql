-- Preserve notes, labels, overrides, timestamps and historical run snapshots.
-- The retired snoozed_until column remains as inert historical data.
UPDATE user_jobs SET state = CASE state
    WHEN 'saved' THEN 'want_to_apply'
    WHEN 'dismissed' THEN 'ignore'
    WHEN 'snoozed' THEN 'new'
    ELSE state END
WHERE state IN ('saved', 'dismissed', 'snoozed');
