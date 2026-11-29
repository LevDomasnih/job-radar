# 0123: Pre-publication security hardening, release hygiene, and ~100-user SQLite scaling

- **Status**: Accepted
- **Date**: 2026-11-29

## Context

A comprehensive pre-publication code, security, deployment hygiene, and 100–1,000-user scalability audit identified several security edge cases, verified runtime bugs, open-source self-hosting friction points, and SQLite/concurrency bottlenecks that would degrade the application well below 100 simultaneous users.

## Decision

### 1. Security & cryptographic hardening
- **Credential validation & Telegram listener isolation**: Enforce printable non-whitespace ASCII in `Vault.encrypt()`/`encrypt_app()`, restrict Telegram tokens to `[A-Za-z0-9:_-]` at the vault/transport boundary, and require strict `@BotFather` format before saving in `POST /connections/credentials/telegram`. Catch `httpx.InvalidURL` in `bot.api()`, `notifications.send_delivery()`, and `admin_notifications.process_one()`, and isolate per-bot polling errors in `bot.listen()` via `asyncio.gather(..., return_exceptions=True)` so one tenant cannot disrupt the shared bot or other tenants. Pass `trust_env=False` in `admin_notifications.py`.
- **Pre-shared-bot Telegram destination guard**: Require a saved personal Telegram bot token before allowing manual `telegram_chat`/`telegram_command_user` edits, and clear any pre-populated unverified IDs on managed-effective accounts during initial shared-bot setup (`shared_telegram.apply_token_change()`).
- **Auth throttling & semaphore scoping**: Scope `Forms.password_slot()` narrowly around Argon2id/re-auth (never holding global slots across slow outbound Telegram API calls) with a bounded 5s wait instead of immediate fail-fast 429s. Add `login_attempts` throttling and `oauth_transactions` cleanup on `POST /account/password`, per-user throttling + in-flight guards on `/connections/check/{kind}` and `/connections/telegram/link`, and `accounts.throttle()` + `Referrer-Policy: no-referrer` on `/join/{token}`.
- **HKDF subkeys & unsubscribe TTL**: Derive dedicated HKDF-SHA256 subkeys inside `Vault` for keyed telemetry pseudonymization (`telemetry_hmac_digest`, fixing the silent unkeyed SHA-256 fallback) and external unsubscribe tokens (`unsubscribe_fernet`, enforcing a 90-day TTL with legacy master-key fallback within TTL).
- **Middleware & telemetry hygiene**: Allowlist oversized-413 route labels, strip control chars/whitespace/backticks from telemetry routes, avoid persisting unauthenticated 4xx events to `system_events`, and apply unified security headers (`CSP`, `X-Content-Type-Options`, `X-Frame-Options`, `HSTS`) on early 413 and 500 responses.
- **Runtime bug fixes**: Use `response.aiter_raw()` in `location_routes.py`, pass `db_path` in `diagnostics.process_alert_email()` daily digests, recover stuck `admin_alert_sends` rows in `diagnostics.recover_alerts()`, replace production `assert` in `cv_parser.check()`, and bound actual decompressed DOCX XML reads in `cv_extract.py`.

### 2. Publication & deployment hygiene
- Restrict Hatchling sdist/wheel targets in `pyproject.toml` so `reports/`, `.github/`, `visuals/`, `data/`, and `AGENTS.md` are never packaged into `dist/`.
- Default container UID/GID to `1000:1000` (with explicit override via `JOB_RADAR_UID`/`JOB_RADAR_GID`), add `noexec,nosuid,nodev` on `/tmp` tmpfs, use a multi-stage `Dockerfile`, blank out host OAuth/SMTP/alert credentials in `compose.development.yaml`, parameterize `compose.public.yaml`, guard `.github/workflows/deploy.yml` so public forks do not fail on `main`, and replace VPS-only `job-radar-diagnose` strings in UI/emails with `docker compose exec web job-radar diagnose`.

### 3. SQLite & ~100-simultaneous-user concurrency scaling
- **Forward-only migration `017_sqlite_scale_indexes.sql`**: Add 11 targeted indexes (`jobs_company`, `sessions_expiry`, `usage_owner_run`, `evaluations_owner_created`, `deliveries_owner_run`, `app_runs_owner_active`, `app_runs_claim_v2`, `app_runs_created`, `telegram_updates_queued`, `login_attempts_reset`, `run_results_job`).
- **Query & storage optimizations**: Rewrite `Inputs.companies`, `inbox`, `queue`, and `applications._check_source_url` to drive from an indexed `owned_jobs` CTE (reducing `Inputs()` on 5k jobs/1.5k companies from ~702 ms to ~1.1 ms); replace non-sargable `substr(created_at, ...)` filters with index-friendly range bounds; enable `PRAGMA synchronous=NORMAL`, `temp_store=MEMORY`, `cache_size=-16000` with inode-keyed one-time per-process WAL/migration init; throttle `sessions.renew()` writes to `ACTIVITY_TOUCH_INTERVAL = 300s` and prune expired `sessions` and `login_attempts` in `rate_limits.prune()`; skip `lookup_session` on `/static/*` and `/healthz`; offload web telemetry and location cooldown checks off the asyncio event loop; batch `run_results` snapshots in one transaction and precompute email digest selections outside `BEGIN IMMEDIATE`; reuse `Inputs` across `GET /runs` estimates and merge duplicate `Store` opens in `opportunity_routes.py`.
- **Concurrent worker, O(1) bot auth & multi-child CV parser**: Support cooperative thread-local deadlines in `deadlines.py` (preserving `SIGALRM` on the main thread), run up to `JOB_RADAR_WORKER_CONCURRENCY` (default `4`, max `8`) concurrent runs inside the single durable worker with a reserved fast-lane interactive slot (`Store.claim(interactive_only=True)`), pre-filter `bot.enabled_accounts()` and `_has_chat_collision()` in SQL with O(1) `bot.authorize()`, and scale `cv_parser.serve()` to 3 concurrent sandboxed children (`listen(32)`) with upload streaming moved outside `cv_routes.slots`.

## Consequences

- Security boundaries and public packaging hygiene are clean for open-source release.
- Comfortable headroom for ~100 simultaneous users on SQLite without altering the three-container architecture or tenant/billing invariants.
- Reaching ~1,000 simultaneous users later remains a separate architectural migration (PostgreSQL + PgBouncer, Redis, multi-worker web tier, webhook Telegram service, and materialized Inbox projections).
