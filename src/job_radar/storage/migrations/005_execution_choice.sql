-- Preserve existing enabled schedules and their cadence. Never enable work here.
ALTER TABLE pipeline_schedules ADD COLUMN mode_selected INTEGER NOT NULL DEFAULT 0 CHECK(mode_selected IN (0,1));
ALTER TABLE pipeline_schedules ADD COLUMN interval_value INTEGER NOT NULL DEFAULT 1 CHECK(interval_value BETWEEN 1 AND 8760);
ALTER TABLE pipeline_schedules ADD COLUMN interval_unit TEXT NOT NULL DEFAULT 'days' CHECK(interval_unit IN ('hours','days') AND (interval_unit='hours' OR interval_value<=365));
ALTER TABLE pipeline_schedules ADD COLUMN first_run_pending INTEGER NOT NULL DEFAULT 0 CHECK(first_run_pending IN (0,1));
UPDATE pipeline_schedules SET interval_value=interval_days,mode_selected=enabled;
