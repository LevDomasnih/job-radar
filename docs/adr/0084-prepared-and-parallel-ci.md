# 0084: Prepared and parallel CI

Status: Accepted (extended by [0093](0093-faster-and-outlier-resilient-ci.md) and [0098](0098-lean-ci-minute-budget.md))  
Date: 2026-11-19

## Context

The last scheduling PR's final browser job spent 12m54s installing browsers/system libraries and 7m38s running functional tests serially. Repeated cold package installation dominated feedback time. CI must retain every functional/native/browser case, the isolated latency check, offline tests, packaging, Compose checks and exact-head release/review requirements.

## Decision

- Pin runners to Ubuntu 24.04 and Python 3.12, matching the application's supported deployment Python instead of inheriting changing runner defaults.
- Run browser jobs in the official Playwright Python Noble image, pinned by version and amd64 manifest digest. The image version must match `uv.lock`. Pulling the prepared image replaces per-commit browser downloads and `apt` installation. Image layers are not guaranteed to be cached on fresh hosted runners.
- Explicitly cache uv dependencies keyed by the lockfile. Continue frozen synchronization; never cache account data, keys or test databases.
- Split functional browser tests into four separate hosted jobs with `pytest-split`'s `least_duration` algorithm and committed measured timings. New tests receive the plugin's average estimate; stale timings affect balance, not inclusion. `scripts/check_browser_ci.py` checks actual collection for complete, non-overlapping coverage and verifies locked image compatibility.
- Run offline Python tests with two `pytest-xdist` process workers. Functional browser shards each run serially on their own runner, avoiding CPU contention between concurrent browsers on a small runner. The `browsers` aggregate fails on any unsuccessful shard; the entire Checks workflow must still pass for production.
- Reuse lazily launched Chromium/WebKit processes per pytest worker. Each test keeps its own context, cookies, database, encryption key, local server and dynamic port. Fixture finalizers close all contexts even after assertion failures; session teardown closes the browser processes. Screenshots use a per-test directory. Preserve every assertion and meaningful wait; leave the benchmark's fresh process and thresholds unchanged.
- Keep the timing benchmark on a separate runner without competing tests. Upload JUnit results and functional screenshots from the explicit non-hidden `test-results/` directory, and retain slowest-test timings in logs. Include the run attempt in artifact names so reruns preserve earlier reports without name conflicts. Missing report uploads fail the job.
- Cancel superseded PR check runs, scoped to that PR. Preserve main-push checks and serialized production deployment; no self-hosted PR execution or release-guard bypass.

## Maintenance and verification

```bash
uv sync --frozen
uv run --frozen pytest -q -n 2 --dist worksteal -m 'not browser'
# Requires locally installed matching Chromium/WebKit; only synthetic accounts:
RUN_BROWSER=1 uv run --frozen pytest -q -n 2 --dist worksteal \
  -m 'browser and not benchmark' --store-durations \
  --durations-path .github/browser-durations.json --durations=20
uv run --frozen python scripts/check_browser_ci.py
# Run separately, with no competing tests:
RUN_BROWSER=1 uv run --frozen pytest -q -m benchmark
```

Commit refreshed browser timings when the suite changes materially. To reproduce one CI shard, use `--splits 4 --group N --splitting-algorithm least_duration --durations-path .github/browser-durations.json` with the functional marker expression. A Playwright upgrade requires updating the browser image version and reviewed digest in both jobs. The coverage/image check fails closed on a mismatched version.

## Consequences

The per-commit path no longer depends on an OS package mirror. Parallel jobs cost more runner minutes and require available account concurrency; runner queues and cold image pulls can still affect wall time. Initial full-CI target is 3–5 minutes, to be assessed from actual GitHub step timings rather than promised from ideal scaling. Changes affect verification infrastructure and test lifecycle only, with no dashboard, schema, provider, notification or scheduling behavior changes.
