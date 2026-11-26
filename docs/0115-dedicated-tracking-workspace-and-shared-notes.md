# 0115: Dedicated Tracking workspace and shared notes

- Status: Accepted
- Date: 2026-11-26
- Supersedes the embedded application editing layout in [0041](0041-manual-application-tracker-and-funnel.md) and the split source/manual detail navigation in [0089](0089-manual-applications-and-telegram-track.md).

## Context

Tracking sent source-linked applications to the posting assessment page, while manual applications had a separate page. A large embedded application panel mixed stage shortcuts, corrections, hidden next actions and collapsed history with the evaluation. Shared notes were farther down the assessment page. The user requested a clean application workspace retaining the same position/company notes and a link to the original evaluation.

## Decision

- All application links open an owner-scoped `/tracking/{id}` workspace. Preserve the list/filter return context through updates and saved evaluation visits. Existing `/jobs/{id}#application` bookmarks display a compact application link; posting pages retain the full evaluation and shared notes, without embedded application editing. Keep the old source-job POST endpoint compatible through the same revision-checked domain service, redirecting to Tracking.
- Lead with role/company, location/application date and separate links to the captured evaluation, current posting evaluation and external original posting. The captured link reads the stored `evaluation_id` with both owner/job checks and displays `match_at_apply` without rescoring it. Missing references are explicitly unavailable, never substituted with later evaluations. No GET writes, paid work or notifications.
- Use one stage editor with an optional explicitly supplied date; never infer skipped-stage dates. Keep next action/follow-up visible and editable independently of date maintenance. Existing stage/outcome/chronology, revision, undo and stop-review rules remain authoritative. Closed applications retain notes/activity and explicit reopen/outcome editing.
- Show recent five activity entries directly; older history remains accessible (100-entry page cap, complete exports). Dated activity updates remain distinct from ongoing position/company notes. Move date maintenance, manual identity editing, company-note selection and deletion into secondary Application details controls.
- Source-linked Tracking editors use the existing `user_jobs.notes`, `company_notes` and `note_versions` records. Reuse the shared note card/editor, history and hash conflicts. Tracking note endpoints return to Tracking on native saves and support existing autosave. Include an application-owned note target as well as a content hash: switching a manual company association must reject an old editor even when both notes were empty.
- Manual notes live in `manual_position_notes` and owner-private `manual_company_notes`, separate from public source identities. Migration `011_tracking_workspace_notes.sql` gives every existing manual application a distinct, empty company note identity and preserves existing notes/history. New manual applications create their private notes atomically. Equal company names never merge; an explicit owner-only company-note selection can share a private company note with other manual applications. Renaming a position/company label does not silently move or delete notes. Existing company notes remain selectable after reassociation; membership and note bodies are owner-bound with composite foreign keys.
- Extend version scopes to `manual_position`/`manual_company`, keeping the same history bound and restore flow. Deleting a manual application removes its position note/history; private company notes/history remain available for deliberate reuse. Account erasure removes all private note rows/history through the existing deferred-FK owner purge. Notes downloads include both manual note collections; historical combined downloads retain manual notes. Notes never enter AI, public source tables, pipeline snapshots or digests.
- Preserve native forms, CSRF/origin protection, safe external URLs, progressive navigation, dark neutral design, mobile reflow and 200% text sizing. Asset revisions already hash all local JS/CSS and change with the shared note editor update.

## Consequences

New workspace and deletion forms also carry a record fingerprint, so a stale form cannot update/delete a different application if SQLite reuses a deleted numeric ID. Existing direct clients retain the revision-checked compatibility contract. Manual position-note targets include their creation identity for the same reason.

Tracking becomes a daily application workspace with a separate evaluation reference. Existing source notes stay shared without copies or synchronization jobs. Manual company sharing is deliberate and private; removing an application does not delete shared company knowledge. The forward-only migration adds private note storage and extends note history, with no resets or automatic source matching.
