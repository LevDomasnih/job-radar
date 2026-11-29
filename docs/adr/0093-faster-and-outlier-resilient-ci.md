# 0093: Faster offline tests, outlier-resilient benchmark and docs-only CI fast path

- Status: Accepted (extended by [0098](0098-lean-ci-minute-budget.md))
- Date: 2026-11-21
- Extends [0084](0084-prepared-and-parallel-ci.md) and [0046](0046-fast-workspace-reads.md).

## Context

After parallelizing browser CI under [0084](0084-prepared-and-parallel-ci.md), three bottlenecks dominated PR feedback time and stability:

1. `browser-benchmark` failed across multiple clean `main` pushes and unchanged PRs on different random routes by 8–71ms because `all(t['ms'] < 500)` over 28 clicks and `all(t['ms'] < 250)` over 7 single-sample prefetched clicks had zero tolerance for a single shared-runner GC/CPU pause.
2. The offline `tests` job (~4m36s) became the critical path — ~1m40s slower than all four Playwright browser shards — because production Argon2id (`time_cost=3, memory_cost=65536, parallelism=2`, ~175ms per hash/verify) ran thousands of times inside test fixtures and login helpers.
3. Pure documentation PRs still executed all 1,200 offline tests, four Playwright browser shards and the timing benchmark (~3–5 minutes).

## Decision

1. **Outlier-resilient workspace benchmark** (`tests/test_workspace_performance_browser.py`):
   - Direct clicks (14 routes × 2 passes): require per-route `min(pass1, pass2) < 400ms` (stricter than 500ms for any real route regression, immune to a single runner pause), overall median `< 250ms` and hard ceiling `max < 1200ms`.
   - Prefetched clicks (7 routes × 2 passes): explicitly assert zero fallback direct HTML fetches (proving prefetch hit `/navigation/context`), per-route `min(pass1, pass2) < 220ms`, overall median `< 180ms` and hard ceiling `max < 600ms`.
2. **Test-only fast real Argon2id** (`tests/conftest.py`):
   - Keep production `src/job_radar/platform/security.py` unchanged (`time_cost=3, memory_cost=65536, parallelism=2, salt_len=16`), verified by a dedicated test (`test_production_argon2_defaults_remain_hardened`).
   - Patch `security.PASSWORDS` and `DUMMY_HASH` in a session-scoped `autouse` test fixture to real Argon2id with `time_cost=1, memory_cost=1024, parallelism=1`, retaining real salting, hashing and verification across the entire suite.
3. **Fail-closed docs-only PR fast path** (`scripts/classify_ci_changes.py`, `.github/workflows/checks.yml`):
   - Keep `checks.yml` running on every PR (never `paths-ignore`, so the VM release guard still sees a passing `pull_request` run on every head).
   - Add a `changes` job using `scripts/classify_ci_changes.py` that outputs `docs_only=true` only on `pull_request` events where every changed path belongs to the explicit docs allowlist (`README.md`, `AGENTS.md`, `src/job_radar/web/AGENTS.md`, `src/job_radar/platform/AGENTS.md`, `docs/**`, `reports/**`); `push` events, empty diffs, git errors or any other path fail closed to `docs_only=false`.
   - On `docs_only=true`, `tests` runs `tests/test_agents_docs.py` and `scripts/schema_inventory.py --check`, skipping browser shards and benchmark while `browsers` validates `changes=success` and `browser-workflows=skipped`.

## Consequences

- `browser-benchmark` remains strict against real per-route, broad or prefetch regressions while eliminating shared-runner single-sample flakes.
- Offline and browser suites run significantly faster both locally and in CI with zero reduction in production password-hashing strength or test coverage.
- Pure docs PRs complete CI in ~30–45 seconds while preserving exact-head release-guard enforcement; any code, test, script, workflow, Compose or asset change continues running the full suite.
