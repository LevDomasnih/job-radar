# 0099: Search preference defaults, Overview in-processing metric and cleaner position cards

- Status: Accepted
- Date: 2026-11-21
- Extends [0032](0032-single-salary-target-and-benefit-flags.md), [0051](0051-position-activity-and-single-shortlist.md), [0061](0061-shared-working-and-posting-languages.md), and [0080](0080-overview-workflow-sections.md).

## Context

Users reported four everyday friction points in the dashboard:
1. Search preferences (`/preferences/search`) and checklists did not clearly explain the default behavior, especially for **Languages I can work in** when no language checkboxes are selected.
2. Overview (`/overview`) showed waiting Inbox matches and human reviews, but had no metric showing how many positions are currently being evaluated in an active run (**In processing now**).
3. Position and run-result cards always displayed `Bonuses: Unknown` and `Equity: Unknown` (or `No`) badges, adding visual noise when benefits were unstated.
4. Opening a position card required clicking the title link or the bottom-right arrow button rather than clicking anywhere on the card header or summary, and cards included a redundant `Back to inbox` button (plus a disabled `Want to apply ✓` button on **Want to Apply** cards).

## Decision

1. **Explain Search preferences defaults and default language behavior**:
   - In `/preferences/search` (`_collection_preferences.html`, `_language_picker.html`, `app.js`), state the defaults explicitly: all employment types, all posting languages (`All languages (default · no posting-language filter)`, with AI review checking mandatory language requirements against the CV and profile), 60-day age limit, 14-day fresh window, and balanced breadth.
   - Surface the active or default employment/language/age summary in the Overview and Search setup checklists (`web/setup.py`, `web/search_setup.py`).
2. **Add "In processing now" metric to Overview Inbox section**:
   - In `web/workspace_routes.py` and `templates/overview.html`, add an **In processing now** row to the Overview **Inbox** section alongside **Selected for you by AI** and **Needs human review**.
   - Count jobs currently being evaluated in the owner's active `pipeline` or `evaluate` run (using the active run's live pending count, or eligible pending/stale non-deferred jobs while a run is newly queued before its queue plan is written) and link to `/runs/<active_run>` when active or `/?view=pending` when idle (`0`).
   - Mark the Overview Inbox section with `data-live="overview-inbox"` (`data-refresh=true` while an active run exists) so live region polling refreshes the count in place.
3. **Show green `Bonuses` and `Equity` card tags only when `yes`**:
   - Update `benefit_tags` in `templates/_components.html` to render `<span class="tag tone-positive">Bonuses</span>` and `<span class="tag tone-positive">Equity</span>` only when the corresponding assessment flag is `'yes'`, omitting `Unknown` and `No` from card tag rows while retaining full `Yes`/`No`/`Unknown` evidence panels on position detail, assessment history, exports, and digests.
4. **Full-card click navigation, bottom-aligned card footers and streamlined card action buttons**:
   - In `static/app.js` and `static/app.css`, make `.job-card` a vertical flex column (`display: flex; flex-direction: column`) with `margin-top: auto` on `.card-bottom` so the score bar and action buttons stick to the bottom of the card across rows with varying text or tag heights, and allow clicking anywhere on a `.job-card` (header, summary, tags, metadata) outside interactive controls (`a`, `button`, `input`, `select`, `textarea`, `label`, `summary`, `.quick-status`) and active text selections to open the position via its title link.
   - In `templates/_job_actions.html`, remove `Back to inbox` from card footers (retaining it on the position detail page) and show only `Mark applied` and `Ignore` on **Want to Apply** (`/matches`) cards (while keeping `Want to apply` and `Ignore` on Inbox cards).

## Consequences

- Search preferences and checklists self-document what happens when fields are left at their defaults.
- Overview gives immediate visibility into in-flight evaluation volume without leaving the home screen.
- Position cards have less badge clutter, simpler action bars, and a larger click target while preserving native link/form semantics, keyboard accessibility, and text selection.
