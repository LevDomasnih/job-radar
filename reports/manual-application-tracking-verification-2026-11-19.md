# Manual application tracking verification

Date: 2026-11-19

Scope: focused self-review of manual application creation/details, the forward
application identity migration, private Telegram drafts/confirmation, directly
affected reads/navigation/exports and owner erasure. This is not an independent
review or a full codebase audit. Base: main `8298db4` (the source tree matches the
previously checked-out `b5c4b1b`; the difference is the merged commit identity).

## Behavior

- Tracking → Add application accepts a position, company, optional link, known or
  unknown application date, current stage and optional timeline note. Both source
  and external records share existing stages, outcomes, dates, follow-ups,
  Overview totals and cohort insights. Manual detail fields can be corrected.
- `/track` guides entry, supports a pipe-separated shortcut and requires explicit
  Save application confirmation. Change details rotates the nonce; `/cancel`,
  expiration and binding invalidation discard the draft. Save is restart-safe.
- Manual records remain owner-private, with no public vacancy/company insertion,
  CV/search prerequisite, AI evaluation, pipeline enqueue or digest creation.
- Per-form keys and conservative owner-scoped URL comparison prevent duplicate
  creation. Existing applications keep their recorded progress; known untracked
  source positions offer the existing Mark applied workflow.
- Native forms, owner authentication, CSRF/origin checks, optimistic revisions,
  filtered return navigation, complete exports and account erasure are preserved.

## Validation

- Focused application/Telegram/tracker/workspace/schema/export/Overview sweep:
  **118 passed**. A final **39 passed** history/export/application sweep covers large invalid route IDs, source
  timeline export compatibility and the unchanged owner/history behavior.
- Broad local offline sweep: **1,171 passed, one live test skipped**; one old test
  directly queried the retired child-table job_id column. That assertion was
  updated to application_id and passed in the focused sweep. The final PR head's
  required CI provides the complete final offline/browser/packaging/Compose run.
- New manual browser workflow: **three passed**, at 320/375/1440 CSS pixels with
  Chromium/WebKit, 100%/200% root sizing, real form submissions, edited details,
  offer closure, private navigation and JavaScript-disabled creation. Repeated
  after the filtered-return correction. Screenshots were visually inspected.
- Existing tracker funnel/outcome browser workflow: **three passed** with the
  same shared panels. Its runtime inputs remain unchanged by the final manual
  navigation/export adjustments; this evidence is reused.
- Schema upgrade checks retain old owner/job associations, revisions, true zero
  scores, dates, milestones, event IDs/notes/timestamps and job URLs. Foreign-key
  checks and integrity checks pass. Deliberately orphaned old history aborts the
  entire upgrade without dropping original tables/history.
- Telegram checks use mocked transports and cover private routing, stale and
  forwarded input, malformed values, callback nonces/expiry/revocation, restart,
  duplicate updates, rollback on failed reply-intent insertion and uncertain
  outbound replies. No live messages, ingestion or paid requests were used.
- Browser timing estimates refreshed from isolated successful executions. Schema
  inventory, changed documentation links, browser shard/image coverage and diff
  whitespace checks are verified before publishing.

## Review findings resolved

1. Fail closed on orphaned migration children instead of silently dropping them.
2. Reject forwarded confirmation messages and recheck the live private binding.
3. Preserve Tracking filters through manual saves and validation redisplays.
4. Preserve source job_id in exported timeline events while storing children by
   application identity, and bound new application-ID lookups.

No unresolved blocking findings. Manual Want to Apply entries, later source
association and separate reapplication attempts remain explicitly outside this
release, as recorded in decision 0089. Production data and deployment were not
modified during this verification.
