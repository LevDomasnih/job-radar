# Installation & configuration

Self-host Job Radar with Docker Compose.

## Prerequisites

- Docker and Docker Compose (`docker compose version`)
- Optional: HTTPS reverse proxy (public deployments), SMTP account (email verification, recovery, digests), Google OAuth client (Google sign-in)

## Quick start

```bash
cp .env.example .env
chmod 600 .env
mkdir -p data
docker compose up --build -d
docker compose exec web job-radar create-user you@example.com --admin
```

This starts `web` (loopback `127.0.0.1:8805`), `worker` (private background runner + mail sender), and `cv-parser` (networkless CV sandbox). Open `http://localhost:8805` and sign in.

## Environment variables (`.env`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `JOB_RADAR_UID` / `JOB_RADAR_GID` | `1000` | Host UID/GID owning `data/` (set to `id -u` / `id -g` if different). |
| `JOB_RADAR_DB` | `data/job-radar.sqlite3` | SQLite database path (Compose maps `./data` to `/app/data`). |
| `JOB_RADAR_MASTER_KEY_FILE` | `data/master.key` | Persistent `0600` Fernet master key file path. |
| `JOB_RADAR_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Allowed `Host` headers (add your domain for public HTTPS). |
| `JOB_RADAR_PUBLIC_ORIGIN` | *(blank)* | Public base URL (e.g. `https://jobs.example.com`) for email/Telegram links and OAuth. |
| `JOB_RADAR_SECURE_COOKIES` | `false` | Set `true` behind HTTPS. |
| `JOB_RADAR_TRUSTED_PROXIES` | *(blank)* | Reverse-proxy CIDR(s) trusted for forwarded headers. |
| `JOB_RADAR_REQUIRE_ADMIN_APPROVAL` | `true` | Default signup policy (`true` = wait for admin approval; `false` = auto-approve after email verification). Overridable live in `/admin`. |
| `JOB_RADAR_WORKER_CONCURRENCY` | `4` | Concurrent runs inside the single durable worker (`1`–`8`, reserving 1 fast-lane interactive slot when `>= 2`). |
| `COMPOSE_FILE` | `compose.yaml` | Compose overlay list (e.g. `compose.yaml:compose.public.yaml` behind HTTPS). |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | *(blank)* | Optional Google sign-in (`openid email`). Blank hides the button. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` | *(blank / 587)* | Optional operator SMTP passed to `worker` only. Port `465` uses implicit TLS; others require STARTTLS. |
| `ADMIN_ALERT_EMAIL` | *(blank)* | Optional email address for operator health alerts. |
| `ADMIN_HEALTH_DIGEST_UTC_HOUR` | *(blank)* | Optional UTC hour (`0`–`23`) for a daily health summary email. |
| `FREEHIRE_API_TOKEN` | *(blank)* | Optional CLI/collection token; public reads require no key. |

> **Per-user keys never go in `.env`.** Each user saves their own encrypted OpenRouter API key and optional Telegram bot token in the dashboard under **Connectors**.

## Optional integrations

- **SMTP email**: Use a verified sender with SPF/DKIM configured. Only `worker` receives SMTP credentials; verification, approval, recovery, and digest emails stay queued cleanly if SMTP is unconfigured.
- **Google sign-in**: Create a Web OAuth client with scopes `openid email` and callback `<JOB_RADAR_PUBLIC_ORIGIN>/auth/google/callback`. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env` (passed to `web` only).

## Local Python development (without Docker)

```bash
uv sync --frozen
uv run job-radar create-user you@example.com --admin
uv run job-radar serve          # Terminal 1
uv run job-radar worker         # Terminal 2
```

For public HTTPS and automated VPS releases, see [deployment.md](deployment.md). For backups and health alerts, see [operations.md](operations.md).
