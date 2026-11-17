# Job Radar code review — 17 November 2026

Remediation update: the ten findings are addressed in the working branch. See the [remediation record](review-remediation-2026-11-17.md) for implementation and verification, and the [refactoring plan](../docs/refactoring-plan.md) for the requested pre-launch entity/schema cleanup. The original findings and evidence below describe the reviewed commit.

Updated against commit `e6ca6c85314dd9e17927cee9badfe9cd6b2a2043` (PR #60). This revision includes exact-commit CI evidence and a focused follow-up review of the merged scoring changes.

## Assessment

The overall architecture is appropriate: a Python application, server-rendered HTML, a single durable worker and SQLite fit this product. The code contains substantial, useful protection around private data and paid work. I would keep that architecture.

The implementation is uneven. Several safeguards are strong in one flow but missing in another: streamed request limits, settings transactions, response validation and external-response bounds. Those inconsistencies cause reproducible availability, data-integrity and account-context defects. The project also carries retired runtime code and browser tests that need maintenance. I would address the findings below before calling it comprehensively safe or fault tolerant.

This was an analysis, with temporary synthetic-account probes. No application fixes, production-data access, deployment, account messages or paid AI requests were performed.

## Scope and evidence

[Machine-readable evidence](code-review-evidence-2026-11-17.json).

- Inspected the backend's authentication, tenancy, settings, CV handling, ingestion, evaluation, accounting, retries, scheduling, delivery, deletion and persistence flows; frontend navigation, polling, forms, location controls, templates and styling; tests, packaging and Compose/CI configuration.
- Inventory: 73 Python source files, 10,503 Python source lines, 52 templates, 581 JavaScript lines and 632 CSS lines. Tests contain 573 named test functions across 70 files, with parametrization expanding their case count.
- The checkout changed during the original review: it began at `457da3ad8e76c7fab20f1855ec5fa67d2ae44524`, then received ranking and test commits. A fixed source/test copy was taken for browser checks and reproduction probes. A second fixed copy was taken at `2301cf0a376c3ade591c02611d703210b604ab5b` for affected-test validation. The application source in both copies is identical. Their tests differ. The current merged commit, `e6ca6c85314dd9e17927cee9badfe9cd6b2a2043`, has exactly the same tracked Git tree as `2301cf0`: `42a3d156566614d806226f2ae32ff84e9df5fb91`. Reusing those checks therefore does not assume that different application code behaves identically.
- Read the newly committed decision 0066 before assessing the ranking migration. Its deliberate new language default and matching-policy migration are not reported as accidental behavior.
- Results of test runs and dependency checks appear below. Exact-commit CI now supplies a complete passing offline suite for `e6ca6c8`: **1,012 passed, 82 skipped**. The earlier seven local failures occurred on a changing checkout and are superseded by the fixed-copy checks and successful merged-commit CI. Browser checks remain separate from that CI result.

P1 means an urgent availability/security defect. P2 means a material correctness, privacy, reliability or verification issue. Confirmed reproduction and source-trace findings are identified separately.

## Follow-up review of the latest commits

Reviewed the changes from `457da3a` to merged commit `e6ca6c8`, including the original ranking commit `3491dad` and upgrade-test correction commit `2301cf0` incorporated by PR #60. Rechecked the known-only scoring formula, zero-weight/true-zero behavior, version-one snapshot loading, exact-stock rubric migration, language/education neutral values, both paid-stage semantic keys, presentation changes and historical upgrade assertions.

The current tree is identical to the final previously reviewed branch head. Findings 1–9 remain open; none of their affected code or dependency declarations changed. The correct adjustment to the original assessment is that the merged backend suite is green. The existing browser test drift and independently reproduced defects are not fixed by that result. No additional regression attributable to PR #60 was established in this follow-up.

The historical test corrections now distinguish current defaults from frozen version-one criteria and compare intentionally compacted settings JSON semantically. That improves the verification evidence; the old seven-failure local run should not be read as seven current backend failures. A new focused run of the ranking tests and existing requirement-gate test passed all **20 cases**. Tracing the latter interaction also exposed finding 10, independently reproduced on the latest head and before PR #60.

## Findings

### 1. P1 — Most form bodies bypass the request-size limit when sent chunked

Sources: [web/app.py](/home/agent/infra/apps/job-radar/src/job_radar/web/app.py:110), [shared form parser](/home/agent/infra/apps/job-radar/src/job_radar/web/app.py:185).

The middleware checks only the declared `Content-Length`, defaulting a missing value to zero. Actual received bytes are bounded for Location preferences and CV uploads, but not for ordinary forms. Parsing happens before CSRF validation. URL-encoded forms also do not gain a byte bound from the multipart parser's field/part options.

**Reproduced:** a 150,086-byte chunked POST to the public `/forgot-password` route returned 200; the identical body with `Content-Length` returned 413. This is a small, safe demonstration of an unbounded path, not a memory-exhaustion attempt. Large or slow bodies can consume web memory/work before admission checks.

**Fix:** enforce actual streamed bytes and a total receive deadline for every form endpoint, with explicit CV/Location limits. Retain the header check as an early rejection. Test chunked URL-encoded input and excessive field counts as well as normal multipart requests.

### 2. P1 — Password operations block the sole web event loop

Sources: [login](/home/agent/infra/apps/job-radar/src/job_radar/web/app.py:367), [confirmation](/home/agent/infra/apps/job-radar/src/job_radar/web/app.py:211), [registration completion](/home/agent/infra/apps/job-radar/src/job_radar/web/auth_routes.py:110).

Async route handlers call synchronous Argon2 hashing/verification directly. Several also perform SQLite operations with potentially long busy waits on that event loop. Offloading session lookup and heavy workspace GETs does not cover these paths.

**Reproduced:** replacing password verification with a controlled 300 ms synchronous operation delayed an unrelated event-loop timer until hashing finished; the timer ran about 335 ms after the request body finished. This proves serialization, without a load attack. Real Argon2 intentionally consumes CPU and memory. Sign-in traffic can delay other users' requests, polling and health checks. Successful logins do not increment the failure-only login counters.

**Fix:** move expensive authentication work into bounded threadpool operations, with operation-owned database connections and admission limits before hashing. Keep password hashing outside write transactions. Add a responsiveness test during password verification, analogous to the existing workspace-read responsiveness checks.

### 3. P2 — Connection/setup saves can overwrite a concurrent CV/profile update

Sources: [connection settings](/home/agent/infra/apps/job-radar/src/job_radar/web/app.py:1083), [setup save](/home/agent/infra/apps/job-radar/src/job_radar/web/app.py:864), [settings persistence](/home/agent/infra/apps/job-radar/src/job_radar/platform/store.py:22).

These routes read an entire Settings object, change a section and later write the entire JSON object without holding a write lock across the read/merge. CV processing runs in another thread and atomically updates that same settings row. A previously read connection-settings object can therefore overwrite the successful upload. The section preference route already demonstrates the safer locked merge.

**Reproduced:** interleaved a CV replacement between a Queue settings read and its save. The Queue POST returned 303; `user_cvs` retained the uploaded document, but `user_settings.cv_context` became null and `profile_version` reverted to 1. The uploaded file and active profile disagreed.

**Fix:** validate expensive/security prerequisites first, then use a short `BEGIN IMMEDIATE` read/merge/write for every section save. Centralize this transaction pattern. Make helpers' transaction ownership explicit: SQLite connection context managers commit on exit and do not provide nested transactions.

### 4. P2 — Backups have weaker filesystem privacy than the live database

Source: [Repository.backup](/home/agent/infra/apps/job-radar/src/job_radar/storage/repository.py:133).

The normal database opener sets mode 0600. Backup creates its directory and SQLite file with process defaults, and the existence check is separate from file creation.

**Reproduced with umask 022:** live database 0600, backup 0644, newly created backup directory 0755. A destination under traversable directories can expose private profiles, notes, identities and account history to other local users. Encryption of provider keys and CVs does not encrypt the rest of SQLite.

**Fix:** create backup destinations exclusively with private permissions and use a private directory. Preserve refusal to overwrite, including races/symlinks. Verify permissions before reopening the backup through Repository, because that opener would chmod it and conceal the defect.

### 5. P2 — Background refresh can mix two account contexts

Source: [refreshProgress](/home/agent/infra/apps/job-radar/src/job_radar/web/static/app.js:401).

Normal navigation validates the returned owner and UI revision. Polling parses returned HTML and replaces `[data-live]` blocks without those checks. It also lacks a total fetch/body-read timeout.

**Reproduced in Chromium:** opened Alice's `/runs`, changed the shared browser session cookie to Bob's, and triggered refresh. Bob's private run-history marker appeared inside the page while its shell still identified Alice. This is an account-switch/display isolation defect; it does not demonstrate an unauthenticated server-side tenant bypass.

**Fix:** share owner/UI/HTML validation between navigation and polling and perform a document load on mismatch. Bound refresh duration so a stalled response cannot leave `refreshing` true indefinitely. Test a second-tab account switch and a deployment revision change during polling.

### 6. P2 — Automatic salary scoring has no reachable normal ingestion input

Sources: [normalization](/home/agent/infra/apps/job-radar/src/job_radar/ingestion/normalize.py:46), [base comparison](/home/agent/infra/apps/job-radar/src/job_radar/platform/compensation.py:19), [assessment validation](/home/agent/infra/apps/job-radar/src/job_radar/platform/evaluation.py:200).

Normalization always sets a supplied salary to `salary_kind='unspecified'`. The server-side comparison requires `salary_kind='base'`, and validation overwrites the AI compensation finding using only normalized metadata. No production writer was found that supplies a base-pay kind. Clear annual base pay in the description cannot remedy this path.

**Reproduced:** normalized a synthetic posting explicitly advertising EUR 130,000–150,000 annual base pay, against a EUR 120,000 target. A cited AI finding of 10 became unknown. Existing successful compensation tests inject `salary_kind='base'` directly, bypassing ingestion.

Conservative treatment of unspecified pay is correct. The functional gap is that the advertised salary comparison cannot automatically obtain supported input.

**Fix:** define a validated, cited extraction path for explicit annual base pay, or clearly expose the limitation in the feature. Keep ambiguous pay unknown. Add a test starting from source payload and posting text rather than a hand-edited normalized row.

### 7. P2 — Valid slow collection can make the worker appear dead

Sources: [worker loop](/home/agent/infra/apps/job-radar/src/job_radar/platform/worker.py:100), [collection phase](/home/agent/infra/apps/job-radar/src/job_radar/platform/service.py:192), [health check](/home/agent/infra/apps/job-radar/src/job_radar/cli.py:119).

**Source trace:** the loop updates `worker_state` before executing a run, but collection does not report progress until all segments finish. Source requests have 60-second individual bounds; a run can continue for 900 seconds. Several individually valid slow requests can exceed the 180-second heartbeat freshness check. Mail-thread updates affect `mail_state`, not this heartbeat.

Consequently, a working collection can be shown as offline and fail the Compose worker health check. Docker restart policy alone does not restart a process merely because it is unhealthy.

**Fix:** update observable progress between bounded source operations, outside HTTP deadline scopes and database transactions, or provide a liveness design tied to bounded ongoing work. Verify a collection lasting more than the freshness window without misclassifying a genuinely stuck worker.

### 8. P2 — Telegram transports lack the bounds used for source and AI responses

Sources: [digest send](/home/agent/infra/apps/job-radar/src/job_radar/platform/service.py:434), [bot API](/home/agent/infra/apps/job-radar/src/job_radar/platform/bot.py:219).

Both eagerly buffer responses and call `.json()` without an explicit byte limit. Their socket inactivity timeout is not an overall deadline. Digest sending also occurs outside the evaluation run's deadline checks. An oversized or slowly trickling upstream response can occupy the only worker or a bot polling cycle.

**Reproduced with a mock transport:** a 3,145,784-byte Telegram response was accepted and the delivery marked sent. No Telegram request was made.

**Fix:** use bounded streaming JSON readers and total request deadlines, preserving existing uncertain-send semantics and checkpoints. The bounded metadata connection check provides an existing pattern; avoid creating a new transport framework.

### 9. P2 — The dependency cap excludes published cryptography security fixes

Sources: [dependency declaration](/home/agent/infra/apps/job-radar/pyproject.toml:9), [lock entry](/home/agent/infra/apps/job-radar/uv.lock:208).

The lock selects `cryptography==47.0.0`; the declaration restricts it to `<48`. A pinned runtime-dependency audit returned seven records for this package, representing four distinct advisories after duplicate IDs were removed. The local installed wheel reports OpenSSL 4.0.0.

Maintainer advisories identify wheel/OpenSSL fixes in 48.0.1, X.509 verifier fixes in 49.0.0 and a PKCS#7 decryption fix in 50.0.0. The current cap excludes each. Sources: [wheel advisory](https://github.com/pyca/cryptography/security/advisories/GHSA-537c-gmf6-5ccf), [wildcard verifier advisory](https://github.com/pyca/cryptography/security/advisories/GHSA-m2h6-j472-rp4c), [chain-building advisory](https://github.com/pyca/cryptography/security/advisories/GHSA-jwv3-5hgf-82ww), [PKCS#7 advisory](https://github.com/pyca/cryptography/security/advisories/GHSA-g6cj-pr64-35w5).

This is a confirmed dependency-maintenance issue, not proof that these vulnerabilities expose user credentials. Application source uses Fernet and JWT RSA verification and does not directly call the flagged X.509 chain verifier or PKCS#7 decryption APIs. The bundled OpenSSL advisory requires separate reachability assessment. Standard-library HTTPS should not be conflated with cryptography's bundled library.

**Fix:** review an upgrade to a supported patched release, update the cap and lock together, and run encryption/decryption, CV snapshot, recovery and Google-sign-in checks. Verify retained ciphertext still decrypts. Add a regular lockfile vulnerability check with explicit reachability triage.

### 10. P2 — Manual requirement corrections do not override automatic exclusion

Source: [score rejection decision](/home/agent/infra/apps/job-radar/src/job_radar/platform/models.py:292).

The normal requirement calculation uses the owner's override, but the separate automatic-rejection calculation still reads an earlier high-confidence `unmet` finding from the assessment. Setting that requirement to `met` or `unknown` therefore cannot clear the model's exclusion when automatic exclusion is enabled. The result can even say `status='excluded'` with no unmet or unknown requirements.

**Reproduced on `e6ca6c8`:** an assessment with a 0.99-confidence unmet Role fit requirement and a technical rating of 8 remained excluded with `match=null` after the owner overrode Role fit to `met`; its `unmet` and `unknown` lists were both empty. Overriding it to `unknown` also left it excluded. With automatic exclusion off, the `met` correction produced Match 8 as expected. The defect reproduced under both matching policies 1 and 2. Executing the original scorer from `457da3a` with the same input confirmed that this is pre-existing, not a regression introduced by the latest ranking commit.

The existing requirement-gate test checks a manual correction only after setting `auto_reject=False`, leaving this interaction uncovered. Users can see a successful saved correction without the corresponding ranking/selection behavior changing.

**Fix:** resolve the effective requirement value once and apply it consistently. When an override is present, use that explicit value for rejection; consult the model's value/confidence only when no override exists. Keep an explicit manual `unmet` eligible for the configured exclusion behavior. Add cases for `met`, `unknown`, `unmet` and absent corrections with automatic exclusion enabled under both policies.

## Existing strengths

- Passwords use Argon2; browser sessions and mailbox proofs use hashed bearer tokens. Recovery revokes sessions, and privileged settings require recent authentication.
- Provider credentials and CV material use authenticated encryption with owner/purpose binding. Frozen CV text is encrypted; evaluation configuration exposes its content hash. Original uploaded files are not served.
- Owner-scoped SQL, CSRF/origin checks, escaped templates, restricted destinations, private-response cache headers and fixed external service origins provide useful boundaries. No unauthenticated cross-tenant database-read exploit was found in the reviewed paths.
- CV parsing is separated from web/worker data and network access, with fresh children, resource limits and syscall restrictions. This is warranted complexity for untrusted documents.
- SQLite page transactions, concurrent migration handling, durable run snapshots, atomic budget reservations and stage-specific attempt barriers protect persistence and spending. Ambiguous paid requests retain reservations rather than being replayed silently.
- Delivery state machines preserve accepted-message checkpoints and distinguish uncertain outcomes. Native forms and links remain available when frontend enhancements fail.

Private profile additions, notes and history are still plaintext inside SQLite. Filesystem access, backups and the server operator remain part of the privacy boundary. Field encryption of CVs/keys should not be described as whole-database encryption.

## Maintainability, abstractions and dead code

The strongest abstractions are the small deterministic domain functions, validated models, explicit owner/purpose encryption, persistent paid-attempt barriers and durable outboxes. SQLite transactions and the exclusive worker lock suit the application's scale. The CV parser's separate process/container limits are justified by untrusted documents. Removing those protections to shorten code would reduce quality.

The largest maintenance problem is inconsistent ownership of transactions and shared state. `create_app()` contains about 1,300 lines of nested route/helpers and passes closures to route installers. Settings, authorization and presentation rules are consequently easy to apply differently across routes. `service.execute_run()` combines collection, queue planning, paid stages, result snapshots and notifications. Its persistence protections are useful, but the orchestration would be easier to audit with named phases and explicit return values.

The frontend appropriately avoids a build pipeline. Its 444-line `app.js` nevertheless implements a substantial navigation/prefetch/history/dirty-form/polling state machine. Sharing response validation and request lifecycle handling would reduce duplication and address finding 5. Small native JavaScript modules are sufficient; a framework replacement is not needed.

There is confirmed unused runtime code. Repository-wide references show no callers for `companies.official_website`, `companies.restricted`, `companies.listing` or `RATING_NAMES`. Their source locations include [companies.py:58](/home/agent/infra/apps/job-radar/src/job_radar/platform/companies.py:58), [companies.py:68](/home/agent/infra/apps/job-radar/src/job_radar/platform/companies.py:68) and [companies.py:286](/home/agent/infra/apps/job-radar/src/job_radar/platform/companies.py:286). Legacy company-writing helpers such as `save_marks`, `save_observation`, `save_product` and `link_job` are called by tests but have no application entrypoint callers. Consider moving fixture-only writers to test helpers while retaining historical readers and migrations. Do not delete old migrations or compatibility tests merely because their feature has no current editor.

An AST scan also found unused imports (`service.for_job`, `worker.os`, and `web.app` imports of `fingerprint`, `safe_url` and `companies`). It found no duplicate same-scope test definitions silently replacing earlier tests. Static searches cannot prove the absence of every dynamically referenced object.

The tests are substantial and include meaningful tenant, cost, failure-isolation, migration, upload and browser behavior checks. The latest commits improve historical verification with an explicit version-one rubric fixture and semantic settings-JSON comparisons. Remaining weak areas include hard-coded migration lists/counts, exact UI-copy selectors, some tests that establish behavior through unreachable hand-built rows, and combinations such as manual corrections with automatic exclusion. Preserve the assertions' purpose while making historical inputs explicit and selecting current user actions. A small lint check would catch the confirmed unused imports without adding architectural machinery.

## Verification

- Current merged-commit CI for **`e6ca6c85314dd9e17927cee9badfe9cd6b2a2043`**: **1,012 passed, 82 skipped**, in 230.05 seconds; source/wheel packaging and production/development Compose checks also succeeded. Verified the workflow's head SHA, successful job/step conclusions and actual test-summary log. [Checks run 44042849796](https://github.com/ValeriiZhyla/job-radar/actions/runs/44042849796). PR #60's reviewed head is `2301cf0`, whose complete tracked tree equals this merged commit.
- Follow-up local checks on `e6ca6c8`: **20 passed** in 4.88 seconds, covering `tests/test_known_evidence_ranking.py` and `tests/test_dashboard.py::test_unknown_coverage_and_requirement_gates`. The separate manual-correction probe confirmed finding 10 under both policies and in the pre-PR scorer. No application code was changed to produce these results.
- Initial full offline run: **1,003 passed, 7 failed, 82 skipped** in 725.51 seconds. It ran against a checkout being modified concurrently. Failures involved migration expectations, historical settings serialization/cache fixtures and changed education/language wording; they are not seven demonstrated production defects.
- Final fixed-copy rerun at `2301cf0`: **112 passed** across application states, company upgrades, CV/profile, focused preferences, simplified destinations, storage and known-evidence ranking. This includes all seven initially failing test areas. The updates came from the concurrent commits, not review edits.
- Browser sweep: **71 passed, 10 failed, 1,011 deselected** in 839.62 seconds. It used the first fixed copy; its application source matches the final fixed copy. Three failures wait for a removed Tracking link inside the Application panel, and three assert retired Search setup copy. A WebKit registration-password screen measured 677px document height in a 664px viewport; its recorded action buttons still fit inside the viewport, so this is a minor compactness/test-expectation issue. One navigation benchmark exceeded its 500ms threshold. Two email-preview failures were caused by this review copy initially omitting a tracked HTML fixture under `reports/`, not by application behavior. Follow-up results are recorded below.
- Browser follow-up after restoring that fixture and removing competing test load: **6 passed, 1 failed** in 71.29 seconds. All four email-digest browser cases passed, the navigation benchmark passed, and Chromium authentication passed. Only the WebKit compactness assertion repeated. Thus the remaining failures from the full browser sweep comprise six stale test expectations and one minor layout/test-expectation issue; the benchmark failure did not reproduce in isolation. This is reuse of passing evidence plus targeted reruns, not a second complete browser sweep.
- Packaging: offline source distribution and wheel builds succeeded.
- Production and development Compose configuration validation succeeded. Services were not started or redeployed for this review.
- Runtime dependency audit: 30 pinned packages examined; seven reported records in one package, four distinct advisory IDs. Findings were checked against maintainer advisories. No dependency upgrade was performed.
- Synthetic probes confirmed findings 1–6, 8 and 10. Earlier probe/browser/build evidence is reused because the relevant tracked inputs are identical to the current merged tree. Finding 7 is a source/control-flow finding rather than a long-duration production experiment. Tests and probes used temporary databases and synthetic values.

The checked CI workflow runs ordinary pytest, packaging and Compose validation, but does not set `RUN_BROWSER=1` or install browser engines. The 81 browser cases are therefore not part of its required green result. Keep a focused browser gate for navigation, account switching, uploads, criterion saving and one native fallback; a broader scheduled/manual browser sweep can retain the expensive layout matrix. Browser-check maintenance is needed before a passing backend CI result can substantiate a frontend-quality claim.

This review did not inspect live user rows, run destructive crash tests against production, scan deployed container images or audit the independent Caddy/release infrastructure. No measured coverage percentage or absence of all vulnerabilities is claimed.

## Recommended order

1. Close actual-body limits and event-loop blocking.
2. Make settings merges atomic, protect backup creation and validate polling identity.
3. Honor manual requirement corrections during automatic exclusion; update/triage cryptography dependencies and repair the browser test gate and stale checks.
4. Bound notification transports and keep worker liveness accurate during collection.
5. Resolve the salary data path, then remove confirmed unused code and simplify orchestration incrementally.

These changes can stay within the present Python/SQLite/server-rendered design.
