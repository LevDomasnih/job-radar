# Workspace responsiveness verification — 2026-11-15

Scope: workspace navigation and the private read paths it uses. No live AI, source, Telegram or email calls. Browser measurements use synthetic data; production profiling opens the existing database read-only without copying private records into development. The supplied HAR stays outside Git: only aggregate paths/timing findings are recorded here, with no cookies, headers containing credentials, query values, account content or response bodies.

## Diagnosis

The HAR contains 33 same-origin requests. Examples of server wait before download: Overview 3,667/1,817 ms, Company notes 1,906/3,497 ms, Applications 1,610 ms and Searches 1,072 ms. Responses are small and transfer in a few milliseconds. `/navigation/context` waits approximately 47–58 ms. Numerous canceled menu prefetches compete with actual selections; the remembered inbox also adds a 303 round trip.

A read-only server profile of 232 existing vacancies reproduced 2,787 SQL statements and 1,705 ms in `inbox`, predominantly repeated classification/regex scans plus per-job company/evidence/retry queries. Opening each Store ran a write transaction for every already-applied migration. Blocking work executed directly inside asynchronous request handlers. This explains why otherwise cheap requests can wait behind another navigation.

## Changes and server measurements

Owner-scoped batched inputs, byte-identical prepared semantic keys, bounded pure-result reuse, compact list reads, targeted detail reads and write-lock-free initialized Store opens remove this repeated work. Heavy read/render operations run in the framework thread pool. Browser prefetch waits for 120 ms of actual intent, the enhanced inbox resolves remembered filters without a redirect, and normal navigation has no “Opening view…” label.

On the same 232 existing jobs after the change: warm inbox samples **68.8, 44.5, 40.2, 41.9, 39.7 ms**, median **41.9 ms**; **14 read statements** plus BEGIN/ROLLBACK. The initial empty-cache read still took **1,283.5 ms**. Warm queue-estimate median was **88.7 ms** with 14 read statements. These are function timings, excluding HTTP/session checks, templates, network and browser paint; they are not production click timings.

## Browser results

[Recorded samples](fast-navigation-verification-2026-11-15.json) use Chromium at 1440×900, 232 synthetic vacancies with approximately 3 KB descriptions and an added 45 ms request delay. Measure click event to main-region replacement followed by animation frame. The first document warms fallback data; direct clicks deliberately bypass hover prefetch. No artificial loading label appeared.

| Scenario | Samples | Median | Range |
| --- | ---: | ---: | ---: |
| Direct click, no prefetch | 18 | 126.4 ms | 86.6–232.3 ms |
| Intent prefetch ready, fresh authenticated context check | 7 | 82.1 ms | 70.0–85.0 ms |

Fast traversal across six menu entries started no fetches. Existing desktop/mobile navigation checks passed for account/session changes, expired sessions, UI revision mismatch, delayed rendering, unsaved edits, history, rapid superseding clicks, network failure and no-JavaScript fallback. These synthetic samples are not p95/p99 or a hard latency guarantee. Phone taps have no prior hover; first loads, material/profile changes and slower networks can exceed 100 ms. The multi-second steady-state server rebuild is removed; all-navigation ≤100 ms remains a target rather than a guarantee.

## Correctness and deployment checks

- Focused existing read, queue, company, navigation, storage and workflow tests: 171 passed / 7 skipped. Subsequent affected checks: 57 passed, then 108 passed; these overlap and are not a sum of unique cases.
- New cases verify private company/product batch equivalence, owner boundaries, exact paid-cache identities, copy isolation, cache bounds, in-place result corrections, evidence expiry, age/closure/retry timing, live settlement changes, transaction preservation, legacy billing rows and estimate/worker decision equivalence. A blocked cold classification does not hold the shared cache lock or delay another owner’s warm hit (three affected concurrency/cache checks passed after review). No cached HTML or authorization decision is introduced.
- An isolated Compose branch stack using `.env.example`, fresh private data and loopback port 8873 passed authenticated reads of all nine sidebar workspaces, private `no-store` responses and health checks. A synthetic profile persisted through both service restarts; SQLite integrity and foreign keys passed. No production credentials or private rows were imported.
- Required PR CI runs the full offline suite, package build and both Compose configurations. The current subscription-authenticated Codex agent reviews the exact final head before merge. Release/pilot preservation is checked separately at rollout.

See [0046](../docs/0046-fast-workspace-reads.md) for invalidation, privacy and deployment invariants. The 32 MiB cache limit measures encoded payloads, not total process RSS or transient request memory. Future much larger accounts still require paging/projection work; this change retains the application's all-opportunity ranking model.
