# Production deployment & releases

This guide documents the maintainer's public HTTPS deployment and automated release workflow. For standard self-hosting, see [installation.md](installation.md).

## Public HTTPS layout

- **Services**: `compose.yaml` + `compose.public.yaml`. Only `web` joins the external `proxy` network (`job-radar:8805`, no published host port); `worker` stays private; `cv-parser` runs with `network_mode: none` over a private Unix socket.
- **Required env**: `JOB_RADAR_ALLOWED_HOSTS`, `JOB_RADAR_PUBLIC_ORIGIN` (HTTPS, passed to both `web` and `worker`), `JOB_RADAR_SECURE_COOKIES=true`, and `JOB_RADAR_TRUSTED_PROXIES` (reverse-proxy CIDR).
- **Registration admission**: Defaults to `JOB_RADAR_REQUIRE_ADMIN_APPROVAL=true` and is toggleable live under **Administration → Account access**.
- **First admin bootstrap**: Prefer the one-time setup link over an inline password:
  ```bash
  docker compose exec web job-radar bootstrap-admin owner@example.com \
    --origin https://jobs.example.com --output /app/data/initial-account.txt
  ```
  The link expires in 24 hours and works only before any administrator exists. `create-user --admin` and `reset-password` remain available interactively.

## Isolated branch development

Start an isolated per-branch Compose stack (separate image, project, and `.development/<slug>/` data—never touching production data or credentials):

```bash
git switch -c antigravity/my-change
sudo ./scripts/develop.sh
sudo ./scripts/develop.sh ps
sudo ./scripts/develop.sh exec web job-radar create-user you@example.com --admin
sudo ./scripts/develop.sh stop
```

Access via `http://127.0.0.1:8806` (set `JOB_RADAR_DEV_PORT=8807` for simultaneous stacks). Use `scripts/develop.sh reset --confirm` to wipe only that branch's `.development/` state. See [development-credentials.md](development-credentials.md) for opt-in `.env` test-account bootstrapping.

## Review & automated release gate

1. Open a PR into `main`; `.github/workflows/checks.yml` runs offline tests, schema inventory check, Playwright browser shards, isolated benchmark, packaging, and Compose validation.
2. Bump `[project].version` in `pyproject.toml` (+ `uv lock --offline`) per SemVer when shipping fixes or features.
3. Record an exact-head review for the final PR SHA:
   ```bash
   python3 /opt/personal-infra/scripts/record-agent-review.py \
     --repo ValeriiZhyla/job-radar --pr NUMBER --head FULL_REVIEWED_SHA \
     --reviewer antigravity \
     --report /path/to/completed-review.txt --approve
   ```
   (`--reviewer codex` is also supported; see [0024](adr/0024-focused-reviews-and-proportional-verification.md) and [0091](adr/0091-agent-reviews-codex-and-antigravity.md).)
4. Merging to `main` triggers:
   - `.github/workflows/release.yml` — tags `vX.Y.Z` and publishes a GitHub Release when `pyproject.toml` introduces a new version.
   - `.github/workflows/deploy.yml` — connects via forced-command SSH (`DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_HOST`) to `/usr/local/libexec/job-radar-release`, which independently verifies every first-parent commit has a merged PR, exact-head `agent-review`, and passing checks before backing up `data/` and replacing containers.

## Maintenance & rollback notes

- Releases build before stopping containers, verify no runs are `queued`/`running`/`cancel_requested` (deferring otherwise), create a private DB + `master.key` backup, and replace containers.
- Failed migrations or readiness checks never auto-downgrade or overwrite persistent data/backups; inspect via `job-radar-diagnose --since 24h` ([operations.md](operations.md)) before restoring or shipping a forward fix.
