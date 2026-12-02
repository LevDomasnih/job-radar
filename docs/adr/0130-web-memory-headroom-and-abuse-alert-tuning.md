# 0130: Web memory headroom, glibc arena bounding, and abuse-alert tuning

- **Status**: Accepted
- **Date**: 2026-12-02

## Context

Production diagnostics on 2026-12-02 revealed two operational issues under live multi-user traffic:

1. **Repeated `job-radar-web-1` restarts under `mem_limit: 512m`**: Without `MALLOC_ARENA_MAX`, glibc created 10+ 64 MiB per-thread malloc arenas across AnyIO's request threadpool as each request opened a short-lived SQLite connection with `PRAGMA cache_size=-16000` (16 MiB) alongside Argon2id (64 MiB) and Inbox reads. Within ~20 minutes of restart, `web` reached 330+ MiB RSS (420 MiB peak) and hit its 512 MiB container ceiling twice in one day.
2. **Noisy `security_abuse_spike` warnings on single-IP drive-by scanners**: `RequestRateLimiter` caps persisted SQLite `http.rate_limit` events at `persist_cap_per_window=25` per IP/bucket per 15 minutes, while `diagnostics.detect_alerts()` paged the admin at `total_blocked >= 25`. Any single anonymous `.env` scanner or icon-polling client cleanly blocked with `429` hit the exact 25-row cap and triggered a warning email even with zero affected accounts. In addition, `/favicon.ico` and `/apple-touch-icon*.png` returned `404` with `Cache-Control: no-store`, preventing browsers from caching the missing legacy icons.

## Decision

1. **Bound glibc arenas and trim per-connection SQLite cache**:
   - Set `MALLOC_ARENA_MAX=2` in `Dockerfile` (covering all services) and `&runtime` in `compose.yaml` (`web` and `worker`).
   - Lower `Repository` default `PRAGMA cache_size` from `-16000` (16 MiB) to `-4000` (4 MiB) to cut per-thread C-heap churn by 4× while relying on the OS page cache.
   - Raise `mem_limit` for `web` and `worker` in `compose.yaml` from `512m` to `2g` (keeping `cv-parser` sandboxed at `512m`) and raise `&common` `/tmp` tmpfs to `64m`; immediately close spooled multipart upload files and clear `request._body` in `cv_routes.py` before acquiring parser slots.
2. **Make operational alerts accurate and resilient**:
   - Gate `security_abuse_spike` on authenticated abuse (`>= 15` blocks from one account or `>= 25` across signed-in accounts) or distributed bursts (`>= 3` distinct IP hashes and `>= 60` persisted blocks in 15m). Single-IP anonymous scanner bursts remain blocked and visible in `/admin?view=health` without paging.
   - Fix dead `sqlite_contention` detection by also counting `sqlite.error` entries from sanitized JSONL logs and emitting `sqlite.error` (`persist=False`) on web `sqlite3.Error` exceptions.
   - Retry failed initial alert emails (bounded `< 3`/hour with 5-minute backoff), allow reminders on previously failed alerts, exclude failed attempts from real alert quota/daily-digest `already` checks, ignore cooldown-deferred runs (`not_before`) in `runs_queue_stuck`, suppress `auth_mail_degraded` stuck checks during maintenance drain, require `>= 2` distinct accounts before paging `CRITICAL` on `smtp_rejected`, and add `systemic_openrouter_rate` + `web_heartbeat_stale` alerts.
3. **Eliminate event-loop blocking, idle SQLite write churn, and heavy/unpruned reads**:
   - Move `application_action`'s initial `Store` lookup off Uvicorn's asyncio event loop into `run_in_threadpool`.
   - Throttle `worker`/`mail` heartbeat writes to 15s (still immediate on startup/state change), add read-only pre-checks before opening `BEGIN IMMEDIATE` in idle bot sync, worker scheduling/claim/deletion, and mail outbox loops, and set `PRAGMA synchronous=NORMAL` on standalone telemetry connections.
   - Omit unused `jobs.raw_payload` from `plan_queue()`/`inbox()` and `app_runs.settings_json` from `history.browse(..., 'runs', ...)`, reuse one job scan across the three `/runs` estimates, scope `Inputs` by `target_job_id`, compute `incomplete_details` via SQLite `json_extract`, and prune old resolved `admin_alerts`, orphaned expired `session_devices`, and >30d `ingestion_pages`.
4. **Cache missing legacy browser icons without session lookups**:
   - Skip `lookup_session` on `/favicon.ico`, `/apple-touch-icon.png`, and `/apple-touch-icon-precomposed.png` (still subject to `anon_ip` rate limiting) and return lightweight `404` responses with `Cache-Control: public, max-age=86400`.

## Consequences

- `job-radar-web-1` stays bounded with ample memory headroom instead of OOM-restarting under multi-user traffic; extends [0123](0123-prepublication-hardening-and-sqlite-scaling.md).
- Admin email alerts remain high-signal for account-level abuse and distributed attacks instead of firing on routine internet `.env` scans; refines [0118](0118-system-health-telemetry-and-admin-alerts.md).
