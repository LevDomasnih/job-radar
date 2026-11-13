# Application tracker verification — 2026-11-13

Scope: [0041](../docs/0041-manual-application-tracker-and-funnel.md), application
routes/store/HTML, discovery-status integration, private export and navigation.
All fixtures use isolated synthetic accounts and vacancies. No live ingestion,
AI generation, Telegram message or email was used.

## Persistence, interfaces and isolation

- Migration from schema 24 preserves every pre-existing table row, credentials,
  settings and history. Reopening is idempotent. Legacy Applied records have
  unknown application dates and score snapshots. Integrity/foreign-key checks pass.
- Applied creates one private tracking record. Every update checks owner and
  expected revision inside an IMMEDIATE transaction. Competing updates admit
  only one writer; stale progress and stale status Undo are rejected.
- Missing CSRF, foreign origins, another owner's application, invalid stages,
  unknown outcomes, future/inconsistent dates and offers at an earlier stage
  are rejected. Validation rolls back milestones/events as well as the record.
- Reopening preserves milestones/history. Correcting a stage removes later
  milestones from insights while preserving events. Untracking/restoring keeps
  original application dates, outcomes and history. Source closure has no effect.
- Ghosting and rejection remain separate at the selected last stage. Skipped
  stages acquire no invented dates. Cohorts exclude unknown application dates
  only when a date range is selected; active applications remain unresolved.
- Match at application is frozen. Reweighting/reevaluation does not rewrite it.
  Timing statistics count only observed date pairs and expose their sample size.
- Private HTML escapes notes/reasons. A second user sees none of the first user's
  tracking, outcomes or events. No admin operational interface gains access.
- Tracking does not create runs, usage, email or Telegram deliveries. Discovery
  state remains Applied, so automatic queue/digest deferral is preserved.
- Timeline pages are capped at 100 events; JSON export includes complete history.

Focused tests cover `test_application_tracker.py`, `test_application_states.py`,
`test_storage.py`, `test_queue.py`, `test_dashboard.py`,
`test_everyday_workflows.py` and `test_workspace_navigation.py`. The required PR
Checks workflow supplies the full offline suite, packaging and Compose checks.

## Browser flows and readability

- New application flow: mark Applied, skip to Interviewing, mark Ghosted at that
  stage, inspect Active/Closed/Insights, reopen and accept an offer.
- Chromium at 320/1440px and WebKit at 375px: new application workspace/cards,
  charts and open application forms reflow at 100% and 200% text size. No panel
  clipping or page overflow in workspace views; no browser script errors.
- App navigation preserves the loaded workspace; ordinary links still work with
  JavaScript disabled. Existing private-status/notes and dirty-form guards remain
  covered at phone/desktop widths. Applied jobs now open tracking controls.
- Browser checks caught and resolved a populated-board template lookup, explicit
  accessible select names and a long enlarged heading. An existing navigation
  assertion now waits for its intended destination before inspecting results.

Browser evidence uses `/tmp/job-radar-application-browser/` for synthetic-only
screenshots of Active, Closed, Insights and application details. Those screenshots
are verification evidence, not production account data.

## Limits

One application per account/vacancy; repeated attempts and external applications
are not modeled. Dates are user-supplied, quick actions default to Europe/Berlin,
and unknown dates stay unknown. Follow-up dates are display-only. Charts describe
recorded cohorts rather than finalized hiring outcomes or causal explanations.
