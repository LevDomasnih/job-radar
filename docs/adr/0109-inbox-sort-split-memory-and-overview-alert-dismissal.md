# 0109: Split Inbox newest sort with persistent preference and Overview alert dismissal

- Status: Accepted
- Date: 2026-11-22

## Context

1. Inbox offered a single `Newest first` (`sort=newest`) sort option based on posting age, with no way to sort by most recently evaluated positions. In addition, navigating to an Inbox link without an explicit `sort=` parameter (such as Overview's `/?view=match` or `/?view=review`) reset sort to `Best match first` and overwrote `workspace_state.inbox_query`.
2. Overview's `Your last run needs attention` error banner remained visible until a newer run started or finished cleanly, giving users no way to dismiss a failed-run alert they had already acknowledged.

## Decision

1. **Split Inbox newest sort and remember last choice (`010_workspace_sort_and_dismissed_alert.sql`, `opportunity_routes.py`, `app.py`, `inbox.html`)**:
   - Split `Newest first` into **Newest postings first** (`sort=newest`, preserving existing URL compatibility, ordered by posting age, posting/discovery timestamp, and ID) and **Newest evaluations first** (`sort=newest_evaluations`, ordered by `evaluated_at` descending with unevaluated positions last).
   - Store `workspace_state.inbox_sort` (owner-scoped) whenever `POST /navigation/context` records an Inbox destination with an explicit `sort=` parameter, without clobbering `inbox_sort` when navigating to a view URL without `sort=`.
   - `GET /` remains strictly read-only and applies the remembered `inbox_sort` whenever no explicit `sort=` parameter is present (unless `?reset=1`), falling back to `match` if a saved criterion sort is no longer enabled.
2. **Per-run Overview alert dismissal (`010_workspace_sort_and_dismissed_alert.sql`, `workspace_routes.py`, `overview.html`)**:
   - Store `workspace_state.dismissed_failure_run_id` (owner-scoped) via CSRF-protected `POST /overview/dismiss-alert` after verifying run ownership.
   - Add a **Dismiss** button to Overview's `Your last run needs attention` banner; dismissing hides the banner for that specific failed `run_id` while preserving run history and automatically showing the banner again if a newer run fails.

## Consequences

- Users can sort Inbox by either newest postings or newest evaluations and keep their chosen sort across tabs and Overview links.
- Users can dismiss acknowledged run-failure banners on Overview without losing visibility into future failures or run history.
