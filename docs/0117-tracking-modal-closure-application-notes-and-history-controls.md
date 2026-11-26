# 0117: Tracking modal closure, application notes, and editable history

- **Status:** Accepted
- **Date:** 2026-11-26

## Context

In the dedicated Tracking application workspace ([0115](0115-dedicated-tracking-workspace-and-shared-notes.md), [0116](0116-direct-application-progression-and-closure.md)):
1. Clicking **Close application** expanded an inline `<details>` form inside `.application-controls`, causing the buttons to wrap and shift vertically.
2. **Next action** and the primary **Activity** feed duplicated external calendar/todo tools and created a noisy audit feed alongside notes.
3. Users needed a dedicated **Application note** (specific to the application process itself, distinct from shared Position and Company notes) and a way to clean up or correct recorded history entries without altering current stage milestones.

## Decision

- **Unified status bar & modal closure:** Combine stage selection and closure into one compact horizontal bar: clickable stage pills (`Applied`, `Screening`, `Interviewing`, `Offer`) move forward or correct backward directly (preserving recorded milestone dates when moving to an earlier stage, eliminating both the `Proceed to … →` button and the hidden `Correct stage` form). Clicking **Close application** (or **Edit closure**) opens a native `<dialog id="close-application-dialog" class="reauth-dialog">` popup under JavaScript (retaining a `.native-only` `<details>` fallback without JavaScript).
- **Notes-first layout without Next action / Activity feed:** Remove the **Next action** section, primary **Activity** section, and duplicate **Posting evaluation** link from `/tracking/{id}` (and show the Overview "Follow-ups due" link only when legacy follow-ups are actually due). Give **Application note** a generous full-width auto-growing canvas (`min-height: 12rem`, no internal scrollbars across browsers) above **Position note** and **Company note**.
- **Third note type — Application note (`012_application_notes.sql`):** Add an owner-private `application_notes` table with composite FK `(user_id, application_id) REFERENCES applications(user_id, id) ON DELETE CASCADE` and extend `note_versions.scope` to include `'application'`. Expose **Application note** above **Position note** and **Company note** in `/tracking/{id}` using the shared note card, optimistic-concurrency hash/target checks, version history, and `/exports/notes`. Application deletion removes `application_notes` and its `note_versions`.
- **Flat Application details with editable/deletable History:** Replace nested accordions inside **Application details** with flat sections (`Dates`, manual `Position details` / `Company notes`, `History · N`, and `Remove`). Support owner/revision-checked `edit_event` (date and note) and `delete_event` (confirmed through `#remove-dialog` under JS, with native form fallback) without mutating current stage or milestone dates.

## Consequences

- Action buttons stay stable with zero layout shift when closing or editing closure.
- The Tracking page focuses directly on stage progression and the three note scopes (Application, Position, Company).
- Existing follow-up columns and `/tracking?view=followups` remain compatible for legacy data and exports without cluttering daily tracking.
