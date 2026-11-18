# Restrained color accents — 18 November 2026

Base: `0452d84db4366d856e66abf44318347f72e70f2a`.

Status: implemented and locally verified; exact-head PR checks and focused review are required before merge.

## Change

Implemented the user-approved [palette and usage](../visuals/color-accents-proposal.md) under [0070](../docs/0070-restrained-semantic-color-accents.md). `theme.css` stores four semantic accents and one tint percentage; `app.css` derives status surfaces and retains the existing fonts, neutral surfaces, control geometry and focus ring. Feature templates use context-specific presentation macros. Application outcome tags and chart marks share a mapping; neutral chart categories sharing ochre have a hatch distinction.

Headline numbers are subdued for pending/stale/review states without changing their values. Unknown and zero remain distinct. Application stages, switches, intentional pauses and disabled choices stay neutral. Ordinary queued/running/sending/reserved work stays gray; uncertainty/intervention is peach. Saved feedback and explicit failures have small sage/coral accents; long notice/error text stays off-white. No model, ranking, cache-key, schema, persistence, request, budget, provider, notification or account behavior is changed.

## Local verification

- Focused offline suite: **36 passed** in 22.60 seconds. Command: `uv run --offline --frozen pytest -q tests/test_status_presentation.py tests/test_opportunity_workspaces.py tests/test_application_tracker.py tests/test_known_evidence_ranking.py`. Log: `/tmp/job-radar-colors-focused.txt`.
- Initial rendered pass: **13 passed** in 79.37 seconds, comprising the five presentation checks, two Chromium/WebKit accent cases, three responsive dashboard cases and three criterion native/enhanced cases. Command: `RUN_BROWSER=1 uv run --offline --frozen pytest -q tests/test_status_presentation.py tests/test_browser.py::test_dashboard_responsive_surfaces tests/test_private_criteria_browser.py::test_private_criteria_controls_and_type_explanations`. Log: `/tmp/job-radar-colors-browser.txt`.
- Final affected pass after the last CSS/run-error refinements: **7 passed** in 24.65 seconds, comprising the five presentation checks and two Chromium/WebKit accent cases. Command: `RUN_BROWSER=1 uv run --offline --frozen pytest -q tests/test_status_presentation.py`. Log: `/tmp/job-radar-colors-final-browser.txt`. These overlapping runs are not summed.
- The new presentation regressions cover routine/disabled choices versus failures, stages versus outcomes, high-score human review and stale results, unknown versus zero, shared Ghosted presentation across Tracking/detail/Insights, and no implicit runs or usage from reads.
- Rendered checks measure actual badge foreground/background contrast, 320px/1440px reflow at 100%/200% text on Inbox, Tracking, Insights, detail, runs, criteria and connections, keyboard/focus retention, monochrome switches and forced-color labels/boundaries. Both Chromium and WebKit pass; the minimum required text contrast is 4.5:1.
- Synthetic screenshots under `/tmp/job-radar-color-accents/` were inspected for desktop Inbox, narrow Tracking and WebKit runs. They show small accents within a predominantly monochrome interface. No production data or credentials were used.
- All application templates compile with the application's custom filter registered. Generated schema inventory, local documentation links and whitespace checks pass. The local component reference uses the real stylesheets and no external assets. Bundled font bytes/declarations and cache policy are unchanged.

## Release boundary

Full offline/browser, benchmark, package/inventory and Compose checks run in PR CI. Passing earlier results are not represented as fresh final-head CI. This is a focused implementation self-review, not an independent audit. No paid generations, external messages or production writes are used for verification. Release uses the existing exact-head review/CI guard and normal DB/key backup; this presentation change requires no database reset or migration.
