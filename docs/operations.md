# Operations and maintenance

## Runtime and persistent data

Job Radar retains its CLI and now has a web service and one durable worker, sharing SQLite and a persistent encryption key. Docker Compose publishes only `127.0.0.1:8805`. Services run as an unprivileged UID with restart policies and health checks. Setup, accounts and public HTTPS configuration are described in [the dashboard guide](dashboard.md). Opt-in dashboard schedules are driven by the durable worker.

The default database is `data/job-radar.sqlite3`; `--db` or `JOB_RADAR_DB` selects another path. Keep live data, backups and full-description review packs excluded from Git. [AGENTS.md](../AGENTS.md) maps modules and tables; [decision 0002](0002-vacancy-identity-and-ingestion-history.md) explains identity and audit history.

## Service operations

```bash
docker compose config --quiet
docker compose up --build -d
docker compose ps
docker compose exec worker job-radar worker --check
docker compose stats --no-stream
```

On this VM use `sudo` for Docker. Avoid dumping container environments or database secret columns. Web readiness is `http://127.0.0.1:8805/healthz`; worker readiness is its durable heartbeat. Test restarts with `docker compose restart`, then check health and data/key persistence. The first administrator is created with the interactive `create-user` command; there is no default password.

## System health, logs and alerting

- **Structured logs**: `web` and `worker` write sanitized rotating JSONL logs (`5 × 10 MB`, mode `0600`) to `data/logs/web.jsonl` and `data/logs/worker.jsonl` (ignored by Git, surviving container replacement). Logs contain route templates, anonymized `user_hash` values and frame-only stack traces — never credentials, bearer URLs, emails, CV text or raw upstream bodies.
- **Email-only admin alerts**: configure `ADMIN_ALERT_EMAIL` (and optional `ADMIN_HEALTH_DIGEST_UTC_HOUR=0..23`) alongside `SMTP_*` in the private application `.env` (passed to `worker` only). In-app health checks run every 60s in `worker`; out-of-band container/host checks run via the `job-radar-watchdog.timer` systemd unit from `personal-infra`.
- **Single-command troubleshooting (for operators and agents)**:
  ```bash
  # On the VPS (combines in-app DB/logs + Docker + host disk/RAM/WAL + watchdog state):
  job-radar-diagnose --since 24h
  job-radar-diagnose --trace <request_id_or_run_id>
  # In-app read-only CLI directly (works on local/dev DBs too):
  uv run job-radar diagnose --since 24h --format md
  ```
- **Dashboard view**: sign in as an administrator and open **Administration → System health** (`/admin?view=health`) for service heartbeats, active alerts, delivery outbox queues, run failure codes and recent system events.

## Schema changes

The pre-launch schema starts at `001_prelaunch.sql`; older development databases are intentionally rejected. Opening a database never resets or converts it implicitly. Preserve any needed historical data with the previous release before using a fresh database. See [0068](0068-prelaunch-current-contract-and-schema.md) and the [entity inventory](schema-inventory.md).

For isolated branch development, `scripts/develop.sh reset --confirm` stops only that branch project and permanently removes its `.development/<branch-slug>` database, uploads and master key. `scripts/develop.sh up` initializes fresh data. This command never resets production `data/`. Do not use it to retain a dataset.

SQL files under `src/job_radar/storage/migrations/` are applied in filename order on database open. Each migration and its `schema_migrations` record commit atomically. Add a forward-only numbered migration; do not edit one already applied. WAL and foreign keys are enabled. Page-level transactions keep job upserts, classifications and ingestion-page audit rows together.

Back up the database before applying a schema change, then verify the migration against an isolated copy. Check SQLite integrity, foreign keys and expected row counts. A hard interruption can leave a `running` ingestion audit entry; previously committed pages remain durable.

## Backup and restore

From the repository root, create a new timestamped destination:

```bash
uv run job-radar backup data/backup-$(date -u +%Y%m%dT%H%M%SZ).sqlite3
```

The command uses SQLite's online backup API and refuses to overwrite an existing file. Validate a copy through SQLite or the repository interface with `PRAGMA integrity_check`, `PRAGMA foreign_key_check` and row-count comparisons. The original experiment's backup validation is recorded in [verification.json](../reports/verification.json).

The dashboard additionally requires `data/master.key`, generated once with mode 0600 and shared by web and worker. Copy it without printing its contents into a private backup location with restricted permissions. The database backup contains encrypted credentials, private profiles and session hashes; protect it accordingly. Keep the matching key when moving/restoring the database. Do not regenerate the key for existing secrets. There is no key-rotation command yet.

To restore, stop web and worker and close CLI writers and preserve the current database and any WAL sidecars. Copy the selected backup to a **new** database path and inspect it using `--db` first. Avoid replacing active files or deleting persistent data and backups.

## Tests and packaging

```bash
uv sync --frozen
uv run --offline --frozen pytest -q
uv build
# Optional local browser checks (run benchmark separately):
uv run playwright install chromium webkit
RUN_BROWSER=1 uv run pytest -q -m 'browser and not benchmark'
RUN_BROWSER=1 uv run pytest -q -m benchmark
```

CI uses prepared, version/digest-pinned browser images and four duration-balanced functional shards; offline Python tests use two process workers. The timing check (`-m benchmark`) stays on a separate runner. Run timing checks without competing test processes. See [0084](0084-prepared-and-parallel-ci.md) for local parallel commands, timing refreshes and shard/image verification.

Regular tests use mocked HTTP and temporary databases. Dashboard coverage includes access checks, tenant isolation, CSRF/origin protection, write-only encrypted secrets, first-admin bootstrap, mailbox proof and password recovery, cache reuse, provider validation, atomic budgets and delivery deduplication/uncertainty. Browser checks use a temporary local server and test-only accounts, never production credentials. Coverage includes parsing, query construction, ignored filters/values, retry and pacing behavior, pagination, upserts, deduplication, associations, transaction rollback, closure safety, classification, reclassification, migrations, backup reopen and reporting. The optional live smoke test makes one public search request:

```bash
RUN_LIVE_API=1 uv run pytest -q -m live
```

Use affected tests and appropriate checks for code changes. Documentation-only changes need content/link verification without ingestion or a live smoke test. Historic counts and checks belong in dated reports; see the [verification snapshot](../reports/verification.json).

## Change workflows

For a search change, update `config/searches.yaml`, inspect `ingest --dry-run`, then use a bounded real run when evaluating discovery behavior. Historical associations remain even when a refined query stops finding a job; run configuration snapshots explain the change. Distinguish current query results from historical segment counts.

For a semantic classifier change, update rules and meaningful regression coverage, bump `VERSION`, run `classify` against the stored dataset and regenerate the report. Compare prior and current versions; do not overwrite raw source facts with interpretations. A new rule version keeps its own classification result, while reprocessing the same version replaces that version's result.

Keep the frozen calibration sample and written review notes distinct from fresh held-out evaluation labels. Report generation cannot manufacture review conclusions. Document significant architectural changes in the next numbered decision and update [the index](index.md).

## GitHub setup

The project is an independent Git repository. With GitHub CLI installed, sign in to the account that should own the repository, then create a private remote if one does not already exist:

```bash
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git
gh repo create job-radar --private --source=. --remote=origin --push
```

Run these from the repository root. Inspect `git remote -v` before creating a remote. Future pushes use the configured remote and authentication. The SQLite dataset and backups are not part of the push. Keep authentication credentials outside project files and Git.
