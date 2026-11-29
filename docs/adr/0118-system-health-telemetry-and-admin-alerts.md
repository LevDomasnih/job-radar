# 0118: System health telemetry, email-only admin alerts and read-only diagnostics

- Status: Accepted
- Date: 2026-11-27

## Context

Job Radar previously tracked durable domain state (`app_runs`, `usage_ledger`, `worker_state`, `mail_state`, delivery outboxes), but had minimal structured application logging, ephemeral Docker container logs wiped on deploy, no unhandled-500 or unexpected run-crash traceback capture, no proactive administrator alerting, and no single read-only troubleshooting command for an operator or AI agent on the VPS.

We wanted meaningful operational visibility and proactive failure alerts without introducing Sentry or heavy monitoring infrastructure, while preserving Job Radar's strict tenant-isolation, secret-redaction and read-only `GET` invariants.

## Decision

1. **Operator-only observability schema (`013_observability.sql`)**:
   - Add `service_heartbeats`, `system_events`, `admin_alerts`, and `admin_alert_sends` with no `user_id` foreign keys so account erasure remains decoupled and zero private workspace content enters operator tables.
   - Bound `system_events` and `admin_alert_sends` hourly in `worker` to 30 days and at most 10,000 event rows.
2. **Sanitized persistent JSONL logs (`platform/telemetry.py`)**:
   - Write rotating JSONL files (`5 × 10 MB`, mode `0600` inside `data/logs/` mode `0700`) per service (`web.jsonl`, `worker.jsonl`) so logs survive container replacement and stay readable by the VM operator without `sudo`.
   - Keep Uvicorn `access_log=False`. Capture route templates (never query strings or bearer URLs), pseudonymized `user_hash` (keyed HMAC prefix, never emails), and frame-only stack traces (never raw third-party exception messages or local variables).
   - Keep normal `GET` requests write-free in SQLite; record `web` liveness on startup and via the `serve` background loop.
3. **Email-only admin alerting (`platform/diagnostics.py`)**:
   - Evaluate application health every 60s in `worker` across web `5xx` errors, unexpected `run_error` crashes, auth/system mail failures, systemic multi-user upstream failures (filtering out single-user key/budget errors), delivery outbox degradation, Telegram listener/bot errors, `cv-parser` sandbox failures, stalled queues/erasures, and SQLite contention.
   - Deduplicate by alert fingerprint with `firing → reminder → resolved` transitions, cooldown windows (6h critical / 24h warning), hard send caps (4/hour, 12/24h), and crash-safe `sending → uncertain` recovery.
   - Send via existing operator `SMTP_*` to explicit `ADMIN_ALERT_EMAIL` on `worker` only (never `web`), with optional `ADMIN_HEALTH_DIGEST_UTC_HOUR` daily summary.
4. **Admin dashboard view & read-only CLI**:
   - Expose **Administration → System health** (`GET /admin?view=health`) showing services, active alerts, delivery outboxes, run failure breakdowns, and recent sanitized system events.
   - Add `job-radar diagnose [--since 24h] [--trace ID] [--format json|md]` opening SQLite strictly read-only (`mode=ro`) and combining DB state with filtered JSONL log slices.
5. **Host VPS layer (`personal-infra`)**:
   - Complement in-app alerts with a non-root `systemd` watchdog timer (checking container state/OOM/restarts, `/healthz`, worker/mail heartbeats, disk, RAM and WAL size) and a unified `/usr/local/bin/job-radar-diagnose` entrypoint.

## Consequences

- Administrators receive timely email alerts for real system failures without Sentry or alert spam from single-user credential/budget issues.
- Both humans and AI agents on the VPS can gather full sanitized system health and correlated logs with a single read-only command (`job-radar-diagnose`).
- Logs and telemetry stay strictly free of credentials, bearer links, CVs, prompts, raw upstream bodies and user PII.
