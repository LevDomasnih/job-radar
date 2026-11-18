# Search customization checklist verification

Date: 2026-11-18

Scope: local changes on `codex/search-setup-checklist`, based on `fe33cabfb779a69924fa705aaafd363653d082b4`. This is a focused self-review of the changed interfaces and behavior, not an independent review or a full application audit. No production deployment or real provider request was performed.

## Behavior verified

- Overview links a first-time owner directly to the automatic checklist. Stock queries are labelled Default until an explicit plan choice.
- Required CV/target role/key/budget state controls generation. Valid saved locations, including the default destination, are ready. Empty optional additions and defaults do not block generation.
- Disabled checkboxes have no form names and cannot be manually submitted. Editing the linked target-role, CV and credential sections updates the checklist on return, with and without JavaScript.
- Section comparisons use the latest usable completed/partial generation rather than failed attempts or the selected historical draft. CV container/filename changes preserve the content comparison. Private CV ciphertext and other-owner generation history are absent from rendered checklist responses.
- Manual Save, preset Apply and generated Use initialize only the owner, in the same transaction as the plan write. Generation and preview alone do not initialize it. An identical draft still requires explicit first use; invalid source filters cannot bypass initialization checks through the idempotent branch.
- Migration from the unchanged pre-launch baseline preserves custom/previously used plans, settings, inbox state, setup state and historical runs. Untouched unused stock queries remain uninitialized. Reopening and foreign-key integrity are covered.

## Checks

The focused non-browser group (`test_search_setup`, `test_search_suggestions`, `test_workspace_completion`, `test_workspace_navigation`, `test_prelaunch_contract`) passed 54 tests with 14 opt-in cases skipped before the final equality/filter refinement. The final search setup/suggestion checks then passed 29 tests, including the added invalid-filter variant; the 26 unaffected prior checks are reused. This covers 55 distinct focused non-browser cases.

The final `RUN_BROWSER=1 ... tests/test_search_suggestions_browser.py` run passed all 5 cases: native 320px, enhanced WebKit 375px and Chromium 1440px generation/preview/edit/apply, plus native/enhanced first-time completion. Three Overview/manual-search/history browser cases also passed in the earlier combined run and are reused for their unchanged behavior. Browser checks include 200% root text enlargement, no page overflow, owner state and no unexpected runs/charges. An initial test navigated away before its enhanced Save completed; waiting for the actual saved confirmation corrected that test race.

Schema inventory consistency, documentation links and `git diff --check` passed. Existing test output includes the upstream Starlette TestClient/httpx deprecation warning.

Synthetic screenshots were inspected at `/tmp/job-radar-search-checklist-browser/` (initial Overview warning and completed checklist at 320/1440px) and `/tmp/job-radar-search-suggestions-browser/` (preview and active states at 320/375/1440px). Final layout uses neutral native checkboxes, linked rows, explicit state text, restrained changed-state color, two wide-screen columns and natural narrow/enlarged reflow.

## Review outcome

No unresolved blocking finding in the changed scope. Owner-scoped reads, source-filter rejection, CSRF/origin admission, optimistic plan/profile checks, live budget checks, queued frozen settings and paid semantic keys remain intact. Initialization adds only presentation state to the existing owner-erased workspace row. The historical unused stock plan has no durable proof of an unchanged manual save before this migration, so it receives first-time guidance unless a prior collection/pipeline intent exists; it is never erased or silently replaced.

## Follow-up: posting age in Search preferences

Moved the posting age limit and fresh window together to Search preferences, with a direct `#posting-age` checklist destination. Connections keeps queue allocation and a read-only age summary. Search-section saves merge only the new age fields and their existing section inputs; connection saves cannot overwrite age fields. Storage, source/evaluation behavior, age bounds, freshness ordering, paid semantic keys and frozen queued runs are unchanged. The Optional heading no longer includes the extra explanatory phrase.

Validation for this delta:

- Focused preferences, everyday workflows, queue behavior, search setup, discovery preferences and shared-language tests: 93 passed.
- Final focused preferences (including six additional validation/editor tests), review remediation and scheduling/unsubscribe tests: 41 passed. These groups overlap in the focused-preferences cases.
- Updated first-time native 320px/enhanced 1440px checklist flows: 2 passed, covering direct navigation, age saves, checkbox state, draft-free readiness, 200% text and no implicit work.
- Updated general dashboard browser flow: 1 passed, covering age editing in Search preferences followed by queue allocation saves in Connections.
- Schema inventory consistency and whitespace checks passed. Desktop and phone Search preferences captures were inspected; native labels, shared control geometry and narrow/enlarged reflow are retained.

Focused review found no unresolved blocker in this delta. Added form fields remain owner/CSRF/origin protected, invalid saves preserve both drafts and persisted settings, queued snapshots stay frozen, and unrelated section saves preserve age values. The existing concurrent connection-save/CV regression now exercises the remaining queue-allocation field and still passes. No provider call, notification or additional migration was introduced.
