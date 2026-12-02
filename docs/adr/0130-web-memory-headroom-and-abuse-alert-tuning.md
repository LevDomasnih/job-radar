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
   - Raise `mem_limit` for `web` and `worker` in `compose.yaml` from `512m` to `2g` while keeping the untrusted `cv-parser` sandbox capped at `512m`.
2. **Require actionable thresholds for `security_abuse_spike`**:
   - Trigger `security_abuse_spike` in `diagnostics.detect_alerts()` only when:
     - a single signed-in account hits `>= 15` blocks (`top_user_count >= 15`), OR
     - signed-in accounts accumulate `>= 25` blocks (`auth_blocked >= 25`), OR
     - a distributed burst hits `>= 3` distinct IP hashes and `>= 60` persisted blocks in 15 minutes.
   - Single-IP anonymous scanner `429` bursts remain blocked, logged in `web.jsonl`, and visible in `/admin?view=health` without paging the admin.
3. **Cache missing legacy browser icons without session lookups**:
   - Skip `lookup_session` on `/favicon.ico`, `/apple-touch-icon.png`, and `/apple-touch-icon-precomposed.png` (still subject to `anon_ip` rate limiting) and return lightweight `404` responses with `Cache-Control: public, max-age=86400` so browsers keep using `/static/favicon.svg` without re-probing on every page load.

## Consequences

- `job-radar-web-1` stays bounded with ample memory headroom instead of OOM-restarting under multi-user traffic; extends [0123](0123-prepublication-hardening-and-sqlite-scaling.md).
- Admin email alerts remain high-signal for account-level abuse and distributed attacks instead of firing on routine internet `.env` scans; refines [0118](0118-system-health-telemetry-and-admin-alerts.md).
