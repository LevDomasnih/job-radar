# 0102: Undecided-by-default AI Inbox tabs and split Pipeline/Budget Overview cards

- Status: Accepted
- Date: 2026-11-22

## Context

1. Previously, Inbox AI tabs (**Selected for you by AI**, `/?view=match`, and **Needs human review**, `/?view=review`) showed every position with that AI verdict regardless of personal decision (`Want to apply`, `Applied`, `Ignored`), unless the optional `decision=waiting` query parameter was set. Because cards render the superseding personal decision badge (`effective_state`) and sort by highest match first, already-reviewed positions floated to the top of **Needs human review** and **Selected for you by AI** even though the user had already acted on them.
2. Inbox rendered a `This month $X.XXX / $Y.Y` `.budget-pill` in its section bar as a holdover from when Inbox was the landing page, while Overview combined pipeline status and monthly spending into one **Pipeline & budget** card alongside a separate **Latest runs** card.

## Decision

1. **Undecided-by-default AI Inbox tabs**:
   - `/?view=match` and `/?view=review` now filter to undecided positions (`state == 'new'`) by default, matching Overview's Inbox decision counts and Inbox's Pool summary counts (`matches` and `review`).
   - Existing `decision=waiting` links remain accepted and equivalent for compatibility; `decision=all` is now supported in `navigation.py` and `opportunity_routes.py` so users can opt into viewing already-decided positions in AI tabs via the **Include decided positions** checkbox under **More** (with a one-click **Show awaiting decision only →** link when active).
   - Switching Inbox tabs resets `decision` so scope filters do not leak across tabs (e.g., into **Ignored**).
   - Overview links directly to `/?view=match` and `/?view=review`.
2. **Overview Pipeline and Budget cards (no budget pill or Run job radar button in Inbox)**:
   - Remove the `This month` budget pill (and unused `store.spending()` query) and the `Run job radar` primary button from Inbox (keeping `View active run →` while a run is active and `Finish setup →` when setup is incomplete; pipeline execution stays on Overview and `/runs`).
   - Replace Overview's bottom **Pipeline & budget** and **Latest runs** cards with two cards:
     - **Pipeline** (`data-pipeline-summary`): combines account pipeline readiness/schedule status with the **Latest runs** subsection and history link.
     - **Budget** (`data-budget-summary`): highlights `This month $X.XXX / $Y.YY` (combined reported + held spend against monthly budget), displays the reported/held/per-run breakdown, and links to **AI & spending** (`/connections?section=ai`) and **Usage history** (`/runs?view=usage`).
3. **Reactive Inbox / Want to Apply filtering & cleaner card bottom**:
   - Mark Inbox/Want-to-Apply filter forms with `data-auto-filter` and hide the `Filter` button with `.native-only` when JS is active (keeping it as a native `GET` submit button when JS is disabled).
   - Select/date/checkbox controls (`sort`, `segment`, `after`, `decision`) trigger an immediate in-place update; text inputs (`q`, `label`) debounce (200 ms, IME-safe) and sync `[data-filter-sync]` regions (`count`, `views`, `scope`, `results`) without replacing the filter form or stealing input focus, aborting superseded requests and persisting Inbox context via `/navigation/context`.
   - Remove the redundant `.card-arrow` button and `Provisional` sublabel from `.job-card` bottom rows (cards are already clickable and the title is a native link); keep `<span class="match-evidence">NN% evidence</span>` hidden at rest (`opacity: 0`) and reveal it on `.match-number:hover`. Full evidence coverage remains visible on detail pages.

## Consequences

- Acting on a position in **Needs human review** or **Selected for you by AI** immediately clears it from those tabs while preserving its stored AI assessment in **Processed**, **All positions**, detail pages, and `decision=all`.
- Monthly AI spend lives in one dedicated Overview **Budget** card rather than duplicating/splitting across Inbox and Pipeline.
- No database schema or API contract changes are required.
