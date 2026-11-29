# 0049: Separate Inbox, Matches and Tracking

Status: Accepted; Applied/tab and Notes changes superseded by [0050](0050-simple-notes-and-applied-tracking.md). Supersedes the daily destinations and Execution placement in [0048](0048-task-focused-workspace-navigation.md). Extends [0041](0041-manual-application-tracker-and-funnel.md), [0031](0031-progressive-workspace-navigation.md) and [0046](0046-fast-workspace-reads.md).

Date: 2026-11-15

## Context

The opportunity inbox combined AI eligibility, personal application decisions and work-mode shortcuts. Users could not clearly distinguish an assessed match from a job they had chosen to pursue. Submitted-application tracking and execution controls also needed distinct places.

## Decision

- Keep Overview, Inbox, Matches and Tracking as the always-visible daily links, in that order. Place Execution between Search customization and Metadata; it contains Runs and Connections & budget. Settings retains Account, optional Administration and session controls. Preserve distinct local icons, native secondary disclosures and mobile More behavior.
- Inbox (`/`) offers Matches, Needs review, Processed and All opportunities. Matches/Needs review/Processed require a current, completed assessment; stale, preliminary and unassessed jobs remain in All opportunities. Processed cards label existing ranking outcomes Approved, Needs review or Mismatch (`match`, `review`, `excluded`). These labels do not change scoring, confidence, automatic-exclusion policy or notification qualification. Hybrid is a job attribute, not an inbox view.
- AI results and personal state are independent. All opportunities includes ignored/applied/selected jobs for inspection. Inbox can select Want to apply or Ignore; applying belongs in Matches or the full vacancy detail. Never automatically shortlist an AI-approved job, and do not reinterpret stale scores as current approval.
- Matches (`/matches`) lists only the account's explicit Want to apply, Applied and Ignored states. It accepts manual selections regardless of AI approval/completeness. Use existing CSRF/revision-guarded status actions; Applied starts/restores the existing private tracker. Ignoring removes active tracking while retaining its history. No automatic application submission or provider call.
- Tracking (`/tracking`) offers In progress, Rejected, Ghosted and Offer, plus existing Insights. In progress contains unresolved pre-offer applications; Offer includes unresolved offers and accepted/declined offers. Rejected/ghosted outcomes remain explicit manual decisions. All closed preserves withdrawn and other historical outcomes. Keep cohort filters, milestones, event history, private frozen scores and funnel calculations unchanged. `/applications` remains a compatible read alias.
- Preserve validated list/filter context when opening a vacancy from Matches or Tracking and after notes/progress saves. Bound `from` to known local list URLs, forbid nested detail destinations/external origins, and restrict mutation redirects to the same vacancy. Context stays in links/forms, never browser storage. Matches does not overwrite remembered Inbox filters; old personal inbox bookmarks redirect to Matches, and old remembered personal views cannot turn a normal Inbox visit into Matches.
- Retain persistent main-region navigation and bounded, identity-revalidated prefetch for Matches. Tracking stays fresh like the earlier application workspace. Keep account-owned read batching, native links/forms, asset-revision fallback and dirty-form/history protections. No schema, stored-state migration, new credentials or worker changes.

## Consequences

AI discovery, personal intent and submitted applications have distinct workspaces. A job can have an AI result and a different personal decision; it appears in each relevant view with both labels. Existing criteria/automatic-exclusion choices continue to determine whether a completed evaluation is Approved, Needs review or Mismatch. Existing application outcomes, settings, run snapshots, credentials and histories remain intact. Native and enhanced navigation both support the new flow.

[Verification](../../reports/workspace-split-verification-2026-11-15.md).
