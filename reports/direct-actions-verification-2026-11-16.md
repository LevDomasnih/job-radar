# Direct profile and criterion actions verification

Date: 2026-11-16

Scope: CV picker/drop submission, criterion enable switches, their native fallback, workspace navigation and owner/security contracts. Base: `ecc3e1fe93dbc783b8617247dea7e20b49edf642`. This is a focused implementation/self-review, not an independent or full application audit.

## Behavior checked

- Choosing/dropping a supported CV uploads once; the redundant enhanced Upload/Replace button is hidden. Native forms retain it. Processing, invalid extension/cancel, parser rejection, revision checks, successful replacement and preservation of the previous CV on errors remain covered.
- Criterion switches perform one explicit desired-state POST, update only on matching owner/UI/criterion/state confirmation, preserve drafts/focus/scroll and announce status accessibly. Native keyboard/POST behavior and editor saves preserving live enabled state remain covered.
- Lost committed responses, wrong workspace confirmations and rejected requests never claim success or replay. A fresh full read recovers the actual state. Pending saves block stale destination reads; a switch superseding an in-flight Back request restores the visible view's history URL.
- Owner/CSRF/origin/unknown-ID guards, no-store responses, repeat desired-state idempotence, account changes and preservation of other owners/frozen runs remain covered. No new AI, source, Telegram or email request is made.

## Evidence

The affected suite comprises 61 cases in `test_private_criteria.py`, `test_private_criteria_browser.py`, `test_cv_profiles.py`, `test_profiles_browser.py` and `test_workspace_navigation.py`. Fifty-six passed initially. Browser recovery/draft-test failures were corrected; all five affected switch cases passed, and both navigation cases passed again after adding Back-request cancellation coverage. The separate existing full dashboard browser flow also passed with automatic CV upload. Reuse successful unchanged cases rather than repeat the full suite locally.

Browser checks use Chromium and WebKit, phone/desktop widths, native no-JavaScript forms and 200% text resizing. The updated phone CV and criterion captures were inspected. Compose was validated and the isolated preview's web/worker/parser became healthy. Its actual restricted parser accepted a synthetic DOCX; enhanced JSON and native toggles persisted without a synthetic-account run or charge.

Production and established local-pilot preservation digests are captured before merge, covering schema/FKs, accounts, raw settings, encrypted credentials/master key, CVs, private presets/drafts, runs, assessments, spending and deliveries. Release readiness, HTTPS, exact image versions, parser isolation and those digests are verified during rollout. Required PR CI additionally runs the full offline suite, packaging and Compose checks before merge.

No migration, paid semantic version change, external request, real CV upload, credential change or persistent-data deletion is part of this change. Existing pending/queued run behavior is untouched.
