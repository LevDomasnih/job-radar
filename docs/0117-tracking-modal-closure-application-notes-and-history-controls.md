# 0117: Tracking modal closure, application notes, and editable history

- **Status:** Accepted
- **Date:** 2026-11-26

## Context

In the dedicated Tracking application workspace ([0115](0115-dedicated-tracking-workspace-and-shared-notes.md), [0116](0116-direct-application-progression-and-closure.md)):
1. Clicking **Close application** expanded an inline `<details>` form inside `.application-controls`, causing the buttons to wrap and shift vertically.
2. **Next action** and the primary **Activity** feed duplicated external calendar/todo tools and created a noisy audit feed alongside notes.
3. Users needed a dedicated **Application note** (specific to the application process itself, distinct from shared Position and Company notes) and a way to clean up or correct recorded history entries without altering current stage milestones.

## Decision

- **Modal closure popup:** Replace the inline close disclosure under JavaScript with a native `<dialog id="close-application-dialog" class="reauth-dialog">` triggered by a stationary button in `.application-controls` (retaining a `.native-only` `<details>` fallback when JavaScript is disabled).
- **Notes-first layout without Next action / Activity feed:** Remove the **Next action** section, primary **Activity** section, and duplicate **Posting evaluation** link from `/tracking/{id}` (and show the Overview "Follow-ups due" link only when legacy follow-ups are actually due). Keep the stage path clean without inline dates.
- **Third note type — Application note (`012_application_notes.sql`):** Add an owner-private `application_notes` table with composite FK `(user_id, application_id) REFERENCES applications(user_id, id) ON DELETE CASCADE` and extend `note_versions.scope` to include `'application'`. Expose **Application note** above **Position note** and **Company note** in `/tracking/{id}` using the shared note card, optimistic-concurrency hash/target checks, version history, and `/exports/notes`. Application deletion removes `application_notes` and its `note_versions`.
- **Collapsed editable/deletable History:** Move the event log into a collapsed `History · N` disclosure inside **Application details**. Support owner/revision-checked `edit_event` (date and note) and `delete_event` (confirmed through `#remove-dialog` under JS, with native form fallback) without mutating current stage or milestone dates.

## Consequences

- Action buttons stay stable with zero layout shift when closing or editing closure.
- The Tracking page focuses directly on stage progression and the three note scopes (Application, Position, Company).
- Existing follow-up columns and `/tracking?view=followups` remain compatible for legacy data and exports without cluttering daily tracking.
