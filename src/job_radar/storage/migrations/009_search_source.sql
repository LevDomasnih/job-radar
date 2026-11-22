-- Record the origin of each account's active search setup without affecting AI caches.
ALTER TABLE workspace_state ADD COLUMN search_source TEXT CHECK(search_source IS NULL OR search_source IN ('starter', 'generated', 'preset', 'manual'));
ALTER TABLE workspace_state ADD COLUMN search_source_label TEXT NOT NULL DEFAULT '';
