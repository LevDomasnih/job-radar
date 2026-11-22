# 0100: Split Posting summary (position_summary) and Posting fit (fit_summary) plus subgrid tag-row alignment

- Status: Accepted
- Date: 2026-11-21
- Extends [0035](0035-posting-fit-without-company-or-growth-scores.md), [0090](0090-jev-luna-default-and-assessment-contracts.md), and [0099](0099-search-defaults-overview-processing-and-card-ux.md).

## Context

1. `Assessment.summary` previously combined role description and candidate-fit commentary, frequently started with boilerplate (`"The posting describes a..."`), and was truncated at 190 characters on cards.
2. Side-by-side cards in `.job-grid` started their `.job-tags` row at different vertical offsets whenever title, location, or summary lengths differed.

## Decision

1. **Split `Assessment` narrative into `position_summary` and `fit_summary`**:
   - Add `position_summary` (max 600 chars) and `fit_summary` (max 2000 chars) to `Assessment` (`platform/models.py`), retaining `summary` with default `""` for backward compatibility with historical evaluations, run snapshots, and exports.
   - Update `assessment_schema()` (`platform/assessment_contract.py`) to request `position_summary` and `fit_summary` (dropping `summary` from the strict model schema) and mirror `position_summary` into `summary` on parse so existing snapshot/digest readers continue working seamlessly.
   - Update the final text-stage prompt (`platform/evaluation.py`) to ask for a crisp, direct 1–2 sentence `position_summary` (<200 chars / ~30 words, no filler lead-ins like *"The posting describes..."*, no candidate commentary) and a concise 2–3 sentence `fit_summary` (<70 words, comparing the role against the candidate's CV, target roles, preferences, and conflicts while attributing employer claims).
   - Bump `EVALUATOR_VERSION` from `4.3.0` to `4.4.0` while keeping `SCREENING_VERSION` at `3.3.0` so cached Jev screenings remain reusable.
2. **UI & digest presentation**:
   - On Inbox / Want to Apply cards (`templates/inbox.html`), render `position_summary` in full without truncation (falling back to the legacy 190-char truncated `summary` for older assessments).
   - On job detail (`templates/detail.html`) and assessment history (`templates/assessment.html`), rename the heading to **Posting summary** and add a **Posting fit** section when `fit_summary` is non-empty. Include **Posting fit** on run results (`templates/run_detail.html`), Telegram digests (`platform/telegram.py`), and email digests (`platform/email_digests.py`).
3. **Subgrid tag-row alignment on `.job-card`**:
   - Wrap upper card content in `.job-card-main` (`templates/inbox.html`) and apply CSS Grid `subgrid` (`grid-row: span 4; grid-template-rows: subgrid`) on `.job-card` (`static/app.css`) so the first line of `.job-tags` aligns horizontally across cards in the same grid row, extra space appears below `.job-tags` on cards with fewer tag lines, and `.card-bottom` + `.quick-status` stay pinned at the bottom.
4. **Decluttered posting detail header**:
   - Move AI and personal/application status tags into `.detail-tags` directly beneath the position title and location (above the buttons).
   - Remove `Position notes` and `Company notes` anchor jump buttons, remove `Mark applied` on undecided (`new`) positions, omit duplicate `Update application →` / disabled current-state buttons on `detail.html`, and show only `Want to apply` + `Ignore` (or `Mark applied` + `Ignore` + `Back to inbox` when `want_to_apply`) above `Original posting ↗`.
   - Move `Evaluate this job ↻` / `Retry evaluation` into the **Posting summary** panel footer (`.assessment-meta`) and render it only when `not job.review_stopped and (job.pending or job.stale or job.retry_reason)` (or `View active run →` while another run is active) so already-evaluated positions never show a redundant no-op evaluation button.
5. **UI interaction coherence cleanup**:
   - Hide disabled current-state buttons on Inbox cards (`_job_actions.html`), gate Inbox `Run job radar` on `configuration_ready` (`inbox.html`, `opportunity_routes.py`), gate `Runs` buttons on pending work / enabled notifications / profile readiness (`runs.html`, `run_routes.py`), hide `Cancel task` while already cancelling (`_search_suggestions.html`), and move inactive-account `Manage access →` outside the re-auth `<form>` (`admin_operations.html`).
   - Hide no-op filter/navigation controls: `Clear filters` on empty Inbox/Want to Apply without active filters (`inbox.html`), `Clear` on Runs history without active filters (`runs.html`), `All closed →` when already on `closed` and duplicate `All stages` (`applications.html`), `Complete history →` when Overview has no runs (`overview.html`), `Next action`/`Follow-up date` on closed applications (`_application_panel.html`), disabled `Disconnect Google` form when no password is set (`account.html`), dependent AI/Notification controls (`connections.html`, `app.js`), and single-page `Page 1 of 1` pagination bars across list views.

## Consequences

- Cards show complete, boilerplate-free position summaries with aligned tag rows and bottom-pinned footers.
- Detail, run-result, history, and digest views clearly separate what the posting offers (**Posting summary**) from how it matches the user's profile (**Posting fit**).
- Existing Jev screening caches stay valid; final text evaluations use the new `4.4.0` semantic key while historical evaluations continue to render cleanly via fallback.
