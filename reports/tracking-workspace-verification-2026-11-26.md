# Tracking workspace verification — 26 November 2026

Scope: focused Codex self-review of the changes after `8a3ea7d`. Earlier pipeline work is the unchanged base, not a new whole-codebase audit. Nothing was pushed, deployed or tested against production data or live AI/Telegram services.

## Behavior and boundaries reviewed

- Tracking uses a separate application identity/page for both source and manual records, preserving list context through edits and captured evaluation visits.
- The captured assessment is checked against both its owner and source position. `match_at_apply` remains historical; a missing reference does not select a later assessment.
- Source notes use the existing position/company records. Manual notes stay in private tables, with explicit company sharing, composite owner foreign keys, hash/target conflicts, bounded history and exports/erasure coverage. Native and enhanced saves stay in Tracking.
- Stage/date/follow-up updates preserve each other's fields and existing chronology/revision/outcome rules. New UI record fingerprints and manual note creation identities reject stale forms after numeric application ID reuse. Closed records retain visible notes/activity.
- Migration `011_tracking_workspace_notes.sql` preserves existing note history and creates distinct manual company identities. No public source entities are created from manual data; no GET performs application/note writes or starts paid work.

## Verification

- Full offline suite: **1,353 passed, 1 skipped**.
- Final targeted workspace/document checks: **16 passed**, including the additional malformed company-selector cases added after the full suite was collected.
- Full functional browser suite: **125 passed**, including native forms, Chromium/WebKit, narrow layouts, 200% text, shared notes, captured evaluation navigation and existing workspace flows. Desktop rendering inspected with synthetic content.
- Rendering benchmark: **passed on isolated recheck** with 232 positions and 45 ms simulated request latency. Direct navigation median 124.8 ms; prefetched median 88.2 ms. The first run flagged Runs at 413.8 ms against its unchanged 400 ms per-route limit; the recheck's best Runs sample was 348 ms. No performance threshold was relaxed.
- Schema inventory, browser CI shard coverage and source/wheel builds passed. Refreshed timing estimates for 14 changed/new browser cases.

No blocking findings remain in the reviewed scope. Deployment/PR exact-head review and required CI remain subject to the repository's explicit deployment approval workflow.
