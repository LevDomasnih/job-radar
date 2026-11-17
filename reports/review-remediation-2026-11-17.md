# Review remediation — 2026-11-17

The ten findings in [the comprehensive review](code-review-2026-11-17.md) are addressed on `codex/review-remediation`, based on `e6ca6c8`. Implementation decisions are recorded in [0067](../docs/0067-review-boundaries-and-reliability.md). The requested [refactoring document](../docs/refactoring-plan.md) includes entity removal, replacement of historical migrations with a fresh pre-launch baseline, explicit transaction ownership, module boundaries and test cleanup.

| Finding | Change | Regression evidence |
| --- | --- | --- |
| 1. Actual request bounds | Streamed byte limits, total deadline and URL-encoded field limits shared by forms; existing Location/CV limits retained | Chunked oversized request, excess fields, stalled receive, existing CV/location suites |
| 2. Web event loop | Sync handlers/database/render stages offloaded; two password admission slots; connection-owned SQLite work stays in its thread | Two blocked password verifications, responsive health request and excess-admission rejection; authentication/session/Google suites |
| 3. Lost settings updates | Connection/setup merges under write lock; password confirmation before lock; settings helper joins caller transaction; criterion callers explicitly commit | CV commits between preliminary read and save; rollback preserves original settings; section/criterion suites |
| 4. Backup privacy | Exclusive file creation with 0600 and new parent directories with 0700 | Permissions under umask 022; existing file/symlink protection; restored database integrity |
| 5. Refresh context | Shared owner/UI validation, HTML/final-URL checks, total timeout and fresh document on mismatch | Chromium/WebKit owner/deployment mismatch tests and stalled-refresh recovery |
| 6. Salary evidence | Shared conservative annual base-pay parsing from actual posting text with direct citations; unchanged unlabelled wire fields | Normalize → persist → deterministic/AI validation tests, ambiguous/monthly/foreign/total/B2B disclosures, cross-passage citations |
| 7. Worker health | Heartbeat checkpoints between source attempts and during long pacing waits, outside signal deadlines and page transactions | Simulated 280-second retry sequence and 240-second pacing wait remain healthy; callbacks run outside HTTP timers/transactions |
| 8. Telegram transport | Streamed caps, absolute deadlines, strict bounded JSON and no automatic send replay | Oversized/trickling sync/async responses, normal full Unicode poll batch, deeply nested JSON, existing uncertain-send/checkpoint/bot tests |
| 9. Dependencies | Cryptography 50.0.2 lock, OpenSSL 4.0.3 wheel | Runtime audit: 30 packages, zero known advisories; credential/CV/proof/Google regression suites |
| 10. Manual overrides | Effective manual requirement value governs both presentation and rejection | Absent/met/unknown/unmet override matrix with auto-rejection and both ranking policies |

Other cleanup removes unused company research URL/list helpers and imports. Browser tests now use the current Tracking navigation and saved-search presentation; authentication spacing fits the WebKit phone viewport without shrinking controls. CI runs the offline functional browser suite in a Chromium/WebKit job and the timing benchmark on a separate runner. The OAuth browser test now waits for completed sign-in before starting another document navigation.

## Verification

- Full offline backend run: **1,049 passed, 87 skipped** in 696.73 seconds. Skips comprise the 86 opt-in browser cases and one live-service smoke test.
- Final targeted checks after small transport/admission/API refinements: **118 passed** in 80.34 seconds, followed by **66 passed** in 23.40 seconds covering source pacing/retries, durable discovery, request/concurrency/override fixes and Telegram bounds. These overlap the full suite and are not added to its count.
- Full browser sweep: **84 passed, 2 failed** in 715.55 seconds. One WebKit OAuth test navigated to Admin before its sign-in request had finished; the test now waits for the authenticated navigation shell. The timing benchmark exceeded its threshold while the backend suite competed for CPU.
- Browser follow-up after that test repair, without the competing backend run: **3 passed** in 37.22 seconds, covering both OAuth viewport cases and the benchmark. Together with the sweep, all **86 browser cases** have passing evidence; this is a full sweep plus targeted reruns, not a second clean full sweep.
- Runtime dependency audit: **30 packages, zero known vulnerabilities**. The installed cryptography 50.0.2 wheel reports OpenSSL 4.0.3.
- Source/wheel build, production/development Compose configuration, frozen lock validation and whitespace checks pass.

The full run preceded the last small poll-size/JSON-parser/pacing refinements; those changes are covered by the final targeted checks. A pre-existing Starlette/TestClient deprecation warning remains informational. Tests use temporary databases, synthetic credentials and mocked external services. No live source/AI work, messages, deployment or destructive schema reset is performed. The refactoring plan is a proposed follow-up, not a claim that its larger schema rewrite is already complete.
