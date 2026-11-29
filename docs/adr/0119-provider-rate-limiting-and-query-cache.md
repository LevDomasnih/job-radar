# 0119: Provider rate-limit coordination, shared Freehire query cache and queue fairness

- Status: Accepted
- Date: 2026-11-27

## Context

Job Radar serves multiple accounts from one VPS IP against Freehire's public search and geo-city endpoints, and executes queued runs through a single durable worker. Previously:
- Identical public Freehire searches across users (such as starter presets) and repeated `/locations/suggest` city prefixes hit Freehire separately on every request with no shared cache.
- `FreehireClient` pacing state was per-instance and in-memory only; a `429 Retry-After >= 30s` failed the current run and immediately allowed the next queued run to hit Freehire again.
- `app_runs` claimed strictly FIFO without distinguishing interactive runs from scheduled runs, and `pipeline_schedules` advanced without jitter or queue backpressure.
- OpenRouter `429` responses had no bounded pre-flight retry even when explicitly accompanied by a short unbilled `Retry-After` header, and no cross-user systemic model-route cooldown existed.

## Decision

1. **Shared public Freehire query cache (`014_rate_limiting_and_cache.sql`, `platform/rate_limits.py`)**:
   - Add `source_query_cache` storing validated public Freehire pages keyed by canonical request parameters (`25m` TTL for `offset=0` newest pages, `3h` TTL for `offset>0` backfill pages, pruned hourly to at most 2,000 rows). Bypass shared cache whenever an account supplies a personal `freehire` API token.
   - Add a 24-hour, 2,000-entry in-memory LRU cache to `/locations/suggest` (`web/location_routes.py`) and short-circuit during active Freehire cooldowns.
2. **Global cross-process pacing & 429 cooldown (`provider_rate_limits`, `provider_rate_events`)**:
   - Atomically reserve pacing slots (`1.2s` default for Freehire) outside HTTP/DB locks and record shared `429` exponential cooldowns (`60s..600s`).
   - Propagate `RateLimitedError` cleanly when zero records have been collected so `run_execution.py` defers the run back to `queued` (`not_before`, up to 3 deferrals) without spurious failure alerts, while `store.claim()` skips `collect`/`pipeline` runs during Freehire cooldown and lets `evaluate`/`notify`/`suggest_searches` runs proceed.
3. **Queue fairness, schedule jitter & backpressure (`store.py`, `scheduling.py`)**:
   - Add `priority`, `not_before` and `defer_count` on `app_runs`. Interactive runs (`priority=0`) claim ahead of scheduled runs (`priority=1`).
   - Add deterministic non-negative per-user stagger (`0..min(30m, 5% of interval)`) on runtime schedules and pause scheduled enqueueing when `>= 25` scheduled runs are already queued.
4. **OpenRouter 429 resilience & observability**:
   - Mirror `402 openrouter_busy` safety: allow at most one unbilled pre-flight retry (reusing the same ledger) only when OpenRouter returns `429` with an explicit numeric `Retry-After <= 15s`; bare `429` responses never auto-retry.
   - Trip a per-model `openrouter:<model>` cooldown only when `>= 2` distinct anonymized accounts hit `429` on that model within 2 minutes; subsequent runs defer pre-reservation with zero held budget.
   - Expose cache hit rate, active cooldowns, deferred runs, sustained Freehire 429 alerts (`freehire_rate_limited`) and worker-persisted `admin_alerts` readiness in `diagnostics.py` and **Administration → System health**.

## Consequences

- Overlapping multi-user Freehire searches and city autocomplete drop upstream request volume dramatically while preserving strict tenant isolation (only public unauthenticated Freehire responses are cached).
- Transient upstream 429s defer runs cleanly instead of cascading into IP bans and noisy failure emails.
- Zero external infrastructure (no Redis/Celery) is required; all state stays bounded and pruned in SQLite WAL.
