# Operations & administration

## Account access & registration policy

Administrators manage accounts under **Administration** (`/admin`):

- **Registration approval policy**: Switch live between **Require administrator approval** and **Approve automatically after email verification** (defaults to `JOB_RADAR_REQUIRE_ADMIN_APPROVAL` from `.env`, failing closed to required).
- **Pending queue**: Approve/reject accounts individually or click **Approve all pending (N)** to approve the entire verified waitlist at once.
- **Operations** (`/admin?view=operations`): View bounded per-account run/cost aggregates, pause/resume schedules, cancel runs, or disable accounts. Private CVs, notes, evaluations, and credentials are never exposed.
- **First admin bootstrap**: Run `docker compose exec web job-radar create-user you@example.com --admin` (interactive password prompt; no default credentials).

## Service health, logs & alerting

- **System health UI**: Open **Administration → System health** (`/admin?view=health`) for service heartbeats, outbox queues, active alerts, and recent sanitized events.
- **Rotating logs**: `web` and `worker` write sanitized JSONL logs (10 MiB active + 5 rotated backups, up to 60 MiB per service, `0600`) to `data/logs/{web,worker}.jsonl`.
- **Admin email alerts**: Set `ADMIN_ALERT_EMAIL` (and optional `ADMIN_HEALTH_DIGEST_UTC_HOUR=0..23`) alongside `SMTP_*` in `.env`. `worker` evaluates health every 60s with deduplication, 4/hour and 12/24h caps, and a 5-minute hold-down on transient warnings (`telegram_bot_poll_error`, `telegram_listener_stale`, `freehire_rate_limited`).
- **Single-command diagnostics**:
  ```bash
  # Read-only in-app health snapshot (works locally or inside Docker):
  uv run job-radar diagnose --since 24h --format md
  # On hosts with the VPS watchdog installed:
  job-radar-diagnose --since 24h
  job-radar-diagnose --trace <request_id_or_run_id>
  ```

## Backup & restore

Always back up **both** the SQLite database and `data/master.key` together (to a private, restricted destination):

```bash
uv run job-radar backup data/backup-$(date -u +%Y%m%dT%H%M%SZ).sqlite3
```

- Uses SQLite's online backup API and refuses to overwrite existing files.
- Never regenerate `data/master.key` for an existing database—encrypted credentials and CVs require the matching key.
- To restore: stop `web` and `worker`, preserve current files/WAL sidecars, verify the backup copy with `sqlite3 <backup> 'PRAGMA integrity_check; PRAGMA foreign_key_check;'` (or read-only `uv run job-radar --db <backup> stats`), then swap cleanly.

## Schema migrations

Forward-only SQL migrations in `src/job_radar/storage/migrations/` run atomically on open. Never edit an applied migration; back up before upgrading. Pre-baseline unversioned databases fail closed and are never auto-reset.

## Running tests locally

```bash
uv sync --frozen
uv run --offline --frozen pytest -q -n auto --dist worksteal -m 'not browser'
uv run --frozen python scripts/schema_inventory.py --check
uv build
# Optional Playwright browser suite:
RUN_BROWSER=1 uv run --frozen pytest -q -n 3 --dist worksteal -m 'browser and not benchmark'
```
