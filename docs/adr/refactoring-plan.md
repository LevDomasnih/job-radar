# Job Radar refactoring plan

Status: Implemented; final verification in [the implementation report](../../reports/prelaunch-refactoring-2026-11-17.md)
Date: 2026-11-17
Baseline: `e6ca6c8`, followed by the review remediation on `codex/review-remediation`
Scope: frontend, backend, entities, migrations and tests before first use

## Objective

Keep the small Python/SQLite application easy to reason about. Prefer explicit functions, typed values and visible transactions over generic services, repositories for every table, dependency-injection containers, a frontend framework or additional background infrastructure. Preserve the legacy Germany engineering CLI and the current dashboard workflows. Simplification should remove behavior and compatibility branches that are no longer needed, rather than merely relocate them.

The ten correctness/security findings are addressed in [0067](0067-review-boundaries-and-reliability.md). This document records the authorized structural cleanup. [0068](0068-prelaunch-current-contract-and-schema.md) describes the implemented decisions and supersedes pre-launch dashboard compatibility clauses.

## 1. Establish one current dashboard contract

Current profile/location/matching models carry several generations of compatibility logic. Before real users exist, keep a single dashboard representation: CV-backed profile, target roles, optional experience/skills/education/filtering notes, destination alternatives, shared languages, current requirements and known-evidence ranking.

Remove dashboard profile versions one/two, retired current-title/education editor fields, relocation/sponsorship editors, historical ranking-policy branches and old form conversion paths after replacing their fixtures. Keep `config/profile.yaml` and the CLI's `Profile` independently supported; legacy CLI defaults do not require legacy dashboard settings.

Keep queued run settings immutable. For fresh databases, only the current version is produced. Retain a small explicit snapshot schema/version for future releases; do not scatter conditional version checks across prompts, templates and scoring. Reject unsupported snapshots with a clear bounded error instead of guessing their meaning.

Acceptance: one dashboard profile/location contract; equivalent content produces stable paid semantic keys; filename, encryption nonce, local weights and UI-only edits do not invalidate paid work; enqueue still freezes owner settings and encrypted CV context.

## 2. Simplify entities before replacing migrations

Use a generated schema inventory with each table's writer, reader, owner, retention and deletion path. The target groups are:

| Group | Target | Cleanup |
| --- | --- | --- |
| Source collection | `jobs`, source searches/membership, ingestion runs/pages, classification results | Keep original wire JSON, page atomicity and the CLI's deterministic versioned results. Separate source facts from dashboard judgments. |
| Identity/security | users, Google identities/transactions, browser devices and token rotations, admission counters, mailbox proofs | Keep ownership and revocation explicit. Remove inert public invitation/signup compatibility once current registration tests replace it; retain private first-admin bootstrap. Do not combine browser tokens with account identities. |
| Owner preferences | one current settings document, encrypted credentials, current CV/revision, upload admission | Keep bounded typed JSON where fields change together. Add a revision for optimistic whole-document operations; section saves still merge under a short lock. Avoid one SQL table per preference. |
| Discovery | owner plans/presets, cursors and personal membership | Keep query identity independent from display names. Preserve newest refresh plus bounded backfill and atomic cursor/page checkpoints. |
| Evaluation/work | runs/results, evaluations, AI attempts and usage reservations | Keep independent entities: a run is orchestration, an attempt records an external request, a reservation protects spend, and an evaluation is reusable evidence. Do not collapse uncertain billing into a retry flag. |
| Personal workspace | user position state/notes, source company identity, company notes, applications/milestones/events | Keep private state separate from source jobs. Company identity can be small; plain notes need no reputation or research subsystem. |
| Delivery/operations | independent email/Telegram outboxes and accepted versions, bot cursors/intents, schedules, operator holds/audit, worker/mail health | Retain accepted-page checkpoints, uncertain-send states and channel independence. Shared transport bounds are useful; a universal outbox state machine is unnecessary. |

Candidates for removal from a **fresh** schema are retired company research attempts/checks/excerpts, structured observations/products/job-product links, company rating marks, unused official website/parent fields and inert invitations. Confirm actual current readers first: some legacy evidence is still accepted by evaluation and some helpers are invoked only by historical tests. Replace those callers or remove the obsolete capability and its tests together. Do not silently feed plain company notes into AI as part of cleanup; their current privacy/purpose contract remains unchanged.

Do not remove tenant foreign keys, composite owner/job constraints, ledger attribution, session families, CV revisions or delivery checkpoints to reduce table count. These model distinct failure and ownership boundaries.

Acceptance: every remaining entity has a live product/CLI owner; no archived research feature survives through test-only writers; owner deletion covers every private row, including frozen CVs and outboxes; two-account isolation tests cover all private read/write surfaces.

## 3. Create a clean pre-launch schema baseline

The system is not in use, so replace the 32 historical SQL migrations with one reviewed baseline after the current model and entity removals are settled. Do this after removing dead readers/writers, not before. Generate the candidate from an empty database built by the existing migrations, then explicitly remove retired tables/columns/triggers/indexes and review the resulting SQL. Preserve named constraints and useful indexes; do not ship a raw SQLite dump without review.

Use only disposable databases during development. Provide an explicit reset command for the branch-specific development volume and document its destructive scope. Database open must never erase or automatically reinterpret an existing database. If an old development database is encountered after baseline replacement, fail with an actionable reset/export message. Keep an optional one-shot export/import tool only if a specific development dataset must be retained; do not maintain a second permanent migration framework.

Update schema-count/version tests to verify observable constraints and fresh install/reopen behavior instead of asserting a list of historical filenames. Keep one upgrade fixture once the baseline has shipped. Move old migration history to Git rather than keeping dead SQL in the runtime package. Update operations documentation and Docker startup instructions in the same change.

Acceptance: fresh CLI/web/worker databases have identical schema; integrity/foreign-key checks pass; concurrent initialization is safe; reopen preserves data; an old database fails safely; backup/restore and account erasure still work. A disposable Compose startup and schema inspection must precede the first release using the baseline.

## 4. Make transactions visible and reduce route size

The remediation makes `save_settings` join its caller's transaction. Extend that convention to other write helpers: operation functions own `BEGIN IMMEDIATE` and commit/rollback; low-level SQL helpers do not enter connection context managers when a caller already owns a transaction. Keep short operations with documented ownership. Do not place password hashes, document parsing or external HTTP inside a write lock.

Split `web/app.py` along existing workflows: authentication/account, profile/preferences/criteria, connections/schedules, opportunities/notes and run/history. Keep app construction, middleware, templates and common request dependencies in the composition root. Pass a small explicit dependency set; do not introduce a service locator or generic CRUD router. Replace dense one-line mutations when touching them with ordinary readable control flow.

Split `platform/service.py` into inbox presentation/preparation, run execution and notification selection/delivery. Keep the run state machine in one readable function that invokes bounded stage functions. Avoid an abstract pipeline engine: the implemented stages are few and have different billing and retry behavior.

Acceptance: each route opens its own connection in the executing thread; settings merges cannot lose a concurrent CV/section update; cancellation, reservation/attempt linkage and page/cursor commits remain atomic; unexpected exceptions roll back all related mutations.

## 5. Tighten frontend boundaries without a framework

Keep server-rendered native forms and links. Extract small functions only for shared document validation, navigation state, criterion switches, CV upload and refresh. Navigation and refresh already share account/UI validation after remediation; preserve the same check for any new HTML insertion path.

Use one cancellation/deadline policy for each network operation, clear timers in `finally`, and coordinate pending saves with navigation. Retain dirty form detection, focus, scroll, accessible status messages and keyboard/native fallback behavior. Never add browser storage for private drafts, HTML, CVs or credentials. Keep location editing separate: its bounded offline/native fallback is materially different from navigation.

Acceptance: Chromium and WebKit tests reject account/deployment mismatches before inserting private HTML; stalled requests recover; unconfirmed switch responses cannot replay; mobile and enlarged-text controls remain reachable; JavaScript-disabled flows still work.

## 6. Remove dead code and make tests describe supported behavior

The remediation removes unused company URL/research-list helpers and unused imports, fixes obsolete Tracking/Search assertions, and adds browser CI. Next, move historical fixture construction out of production company-writing APIs before deleting those APIs. Move email preview HTML from `reports/` into a dedicated test fixture if tests continue to require it; generated reports should not be a runtime test dependency.

Replace repeated full-app setup with focused fixtures where ownership/HTTP integration is not being tested. Keep meaningful cross-boundary tests for isolation, byte/time limits, transaction rollback, money reservations, uncertain external outcomes and parser isolation. Remove tests for deliberately removed product behavior. Avoid tests that only duplicate a helper's implementation or freeze incidental copy, dictionary ordering, exact migration filenames or private function structure.

Keep controlled browser performance measurements separate from functional CI assertions if wall-clock thresholds prove sensitive to runner contention. Use request counts, bounded database query counts and event-loop responsiveness tests for deterministic regression gates. Keep a small opt-in real-service smoke test; never make paid generations or send messages in the offline suite.

Acceptance: every test maps to a supported contract or failure mode, browser tests run in CI, no test-only production mutation API remains, and all offline suites pass from a clean checkout.

## Delivery order

1. Land the review remediation and regression coverage.
2. Consolidate dashboard settings/snapshots and delete retired UI/model paths.
3. Remove unused company/research entities and their fixture-only APIs.
4. Replace historical migrations with the reviewed baseline and explicit development reset procedure.
5. Split large route/run modules and finish transaction ownership cleanup.
6. Consolidate fixtures and remove obsolete tests, then run full backend/browser checks and disposable Compose verification.

Keep these as small reviewable changes. Finish each with updated documentation and relevant checks; do not combine schema replacement, route extraction and frontend behavior changes into one unreviewable rewrite.
