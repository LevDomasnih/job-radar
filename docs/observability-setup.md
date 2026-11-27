# System health, email alerts and VPS diagnostics setup

Job Radar tracks operational health without Sentry or external monitoring infrastructure. It combines persistent sanitized JSONL logs (`data/logs/`), bounded 30-day SQLite telemetry, an **Administration → System health** dashboard tab, email-only administrator alerts, and a host-level VPS watchdog + `job-radar-diagnose` command managed in `/opt/personal-infra`.

## 1. Configure administrator alert email in `.env`

In the deployment's private `.env` (mode `0600`, alongside existing `SMTP_*` keys — never commit credentials):

```ini
# Required for email-only admin alerts (read by worker and host watchdog):
ADMIN_ALERT_EMAIL='admin@your-domain.example'

# Optional daily "all green" health summary (UTC hour 0..23; leave blank to disable):
# ADMIN_HEALTH_DIGEST_UTC_HOUR=7
```

- `ADMIN_ALERT_EMAIL` and `SMTP_*` are passed to `worker` only (never `web`).
- The host-level `systemd` watchdog parses the same `0600` `.env` file directly (never sourcing it as shell code), so SMTP credentials are not duplicated.
- After editing `.env`, apply the updated worker environment by deploying the reviewed release (or re-running **Deploy production** on `main`).
- Leaving `ADMIN_ALERT_EMAIL` unset disables outgoing alert emails cleanly (ideal for local development stacks).

## 2. Install the host VPS watchdog & `job-radar-diagnose`

From `/opt/personal-infra` on the VPS (after reviewing the scripts):

```bash
cd /opt/personal-infra
sudo ./scripts/install-job-radar-observability.sh
```

This installs:
- `/usr/local/libexec/job-radar-watchdog` + `job-radar-watchdog.timer` (runs every 2 minutes as non-root `agent` in the `docker` group; checks container state/health/restarts/`OOMKilled`, `web /healthz`, read-only SQLite `worker_state`/`mail_state` heartbeats, WAL bloat, disk, and RAM).
- `/usr/local/bin/job-radar-diagnose` (single read-only troubleshooting command for operators and AI agents).

## 3. Verify setup

```bash
# Check timer status
systemctl status job-radar-watchdog.timer --no-pager

# Dry-run host watchdog (no email sent, no state written)
/usr/local/libexec/job-radar-watchdog --dry-run

# Optional: send one test email via SMTP_* + ADMIN_ALERT_EMAIL
/usr/local/libexec/job-radar-watchdog --send-test-email

# Run the unified read-only diagnostic bundle
job-radar-diagnose --since 24h
```

In the web dashboard, sign in as an administrator and open **Administration → System health** (`/admin?view=health`) to verify all service heartbeats and confirm **Alert email: ready**.

## 4. Day-to-day troubleshooting

- **Alert emails**: `worker` evaluates app health every 60s (web 5xx, unexpected `run_error` crashes, auth/system mail failures, systemic multi-user upstream errors, delivery outbox degradation, Telegram listener/bot errors, `cv-parser` failures, stalled runs/deletions, SQLite contention). Alerts deduplicate with `firing → reminder (6h critical / 24h warning) → resolved` transitions and cap at 4/hour and 12/24h. Single-user API-key or budget errors never page the admin.
- **Investigating an incident**: run `job-radar-diagnose --since 24h` (or `job-radar-diagnose --trace <request_id_or_run_id>` using the reference ID from an error page or alert email).
- **Retention & privacy**: `data/logs/{web,worker}.jsonl` rotate at `5 × 10 MB` (mode `0600` in `0700` dir); SQLite `system_events` prune hourly to 30 days / 10,000 rows. Logs and diagnostics use route templates, frame-only tracebacks, and pseudonymized `user_hash` values — never credentials, bearer URLs, emails, CV text, prompts, or raw upstream bodies.

See [0118](0118-system-health-telemetry-and-admin-alerts.md) and [operations](operations.md) for architecture details.
