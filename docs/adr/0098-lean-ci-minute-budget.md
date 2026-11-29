# 0098: Lean CI minute budget and consolidated PR jobs

- Status: Accepted
- Date: 2026-11-21
- Extends [0084](0084-prepared-and-parallel-ci.md) and [0093](0093-faster-and-outlier-resilient-ci.md).

## Context

GitHub Actions bills each job separately and rounds every job up to the next whole minute. With [0084](0084-prepared-and-parallel-ci.md) and [0093](0093-faster-and-outlier-resilient-ci.md), a 3m10s `Checks` run spawned 8 separate jobs (`changes` 13s → 1m, `tests` 89s → 2m, four `browser-workflows` container shards ~150s each → 12m, `browser-benchmark` 58s → 1m, and `browsers` 2s → 1m = 17 billed minutes per run, pulling and initializing the Playwright container 5 times). In addition, `push: branches: [main]` in `.github/workflows/checks.yml` re-ran the full 17-minute suite on every merge even though `/usr/local/libexec/job-radar-release` verifies the merged PR's `pull_request` check run on the reviewed PR head SHA.

## Decision

1. **PR-gated `Checks` with manual dispatch** (`.github/workflows/checks.yml`):
   - Trigger `Checks` on `pull_request` against `main` (required by `/usr/local/libexec/job-radar-release`) and `workflow_dispatch`, removing duplicate post-merge `push: branches: [main]` full-suite runs while `Deploy production` (`deploy.yml`) continues triggering on `push: branches: [main]`.
2. **Fold `changes` into `tests` and gate browser containers on `tests`**:
   - Run `scripts/classify_ci_changes.py` inside `tests` (which already completes in ~89s within a 2-minute billing bucket) and expose `outputs.docs_only`.
   - Set `browser-workflows` to `needs: [tests]` and `if: ${{ needs.tests.outputs.docs_only != 'true' }}`, eliminating the standalone `changes` and `browsers` VMs (2 billed minutes saved per run) and skipping browser container startup whenever an offline test, schema inventory check, browser-shard coverage check, package build or Compose validation fails.
   - Pure docs-only PRs run only the single `tests` job (~1 billed minute total).
3. **Two balanced serial browser shards with sequential isolated benchmark** (`scripts/check_browser_ci.py`, `tests/test_ci_configuration.py`):
   - Reduce `browser-workflows` from 4 shards to 2 balanced serial shards (`--splits 2`), cutting duplicate Playwright container pulls and `uv sync` setup from 5 container VMs to 2 while keeping single-worker browser execution per runner.
   - Run `Isolated browser timing check` (`pytest -q -m benchmark`) as a sequential step in shard 1 after shard 1's functional tests complete, preserving process isolation with zero competing test processes while eliminating the separate `browser-benchmark` VM.
   - Enforce in `scripts/check_browser_ci.py` that `browser-workflows` pins the locked Playwright image digest, covers every functional browser test exactly once across the configured shards, and includes the `Isolated browser timing check` step.

## Consequences

- Billed GitHub Actions minutes drop from ~17 minutes per PR push + 18 minutes on merge (~35–52 minutes per PR lifecycle) to ~10 minutes per code PR push (~1 minute for docs-only PRs) + 1 minute on merge (~60–70% reduction in monthly Actions compute burn).
- Exact-head PR review and VM release-guard verification (`/usr/local/libexec/job-radar-release`), 100% offline/browser/benchmark test coverage, and zero-contention serial browser execution remain unchanged.
