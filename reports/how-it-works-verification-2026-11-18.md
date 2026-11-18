# How it works and Overview configuration verification

Date: 2026-11-18. Scope: working-tree changes on `codex/how-it-works-readiness`, based on `451831d`. Focused self-review, not an independent or full-codebase audit. Production was not modified.

## Behavior reviewed

- `/setup` is authenticated, read-only help with section links, a return to Overview, and its own selected menu link between Notes and Settings.
- Password and Google sign-in default to Overview; valid explicit local destinations remain intact. First-admin bootstrap opens the guide. Incomplete profile run admission returns to Overview.
- Overview derives linked native disabled checkboxes from current owner settings, CV/target-role admission, explicit search initialization, revision-bound credential status and available budget including holds. Ready defaults, deliberately paused searches, manual execution and disabled optional channels do not create missing requirements.
- Enabled Telegram delivery/commands and email require their saved configuration. Rules-only review without text briefs does not require paid credentials or budget. No provider check, generation, collection, send, new completion flag or GET mutation is introduced.
- Reviewed the shared checklist macro extraction, owner filters, escaped settings, credential/CV privacy, unchanged server/worker guards, schema-free persistence and enhanced/native navigation.

## Offline verification

Focused coverage passed across Search setup, workspace completion/history, everyday workflows, Google authorization, compensation, workspace navigation, explicit search choice, CV profiles, run failures and sessions. Successful results were reused for unchanged inputs; changed assertions and the final checklist display were rerun.

Final focused reruns:

- `uv run --offline --frozen pytest -q tests/test_setup.py tests/test_everyday_workflows.py::test_invitation_finishes_signup_and_bootstrap_is_single_use tests/test_google_auth.py tests/test_compensation.py::test_single_target_ui_accepts_a_high_target_without_retired_maximum tests/test_search_setup.py::test_explicit_manual_save_and_preset_application_initialize_only_the_owner` — 53 passed.
- CV profiles, run failure alerts and sessions — 67 passed; the two parametrized identical-generated-search cases were validated in the final rerun below.
- `uv run --offline --frozen pytest -q tests/test_setup.py tests/test_search_setup.py::test_identical_generated_plan_still_needs_explicit_first_use tests/test_compensation.py::test_single_target_ui_accepts_a_high_target_without_retired_maximum` — 7 passed.
- Schema inventory regenerated for changed SQL reader references; `uv run --offline --frozen python scripts/schema_inventory.py --check` and `git diff --check` passed. No schema migration.

## Browser verification

Sixteen affected cases passed using isolated synthetic accounts and local Chromium/WebKit: new guide/checklist (3), CV enrichment/upload flow (3), grouped navigation with/without JavaScript (6), initial search checklist completion (2), and Google sign-in/account flows (2). Coverage includes 320, 375 and 1440 pixel widths, native fallback, in-place navigation, correct selected menu state, ochre warning border, ready-warning removal, 200% root text size and no page-level horizontal scrolling. Enlarged guide words wrap at 320px. Synthetic traffic was restricted to the local test server.

Screenshots were inspected at `/tmp/job-radar-how-it-works/guide-1440.png` and `/tmp/job-radar-how-it-works/overview-1440.png`; the directory also contains narrow-width captures. No real CVs, credentials, paid provider calls, source requests or messages were used. The full offline suite and CI were not run for this local change.
