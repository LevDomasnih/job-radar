# Standalone CLI & freehire API

Job Radar includes a standalone CLI for direct vacancy ingestion and deterministic classification (independent of the web dashboard's AI pipeline).

## Setup

```bash
uv sync --frozen
uv run job-radar --help
```

Global options (`--db`, `--master-key-file`, `--search-config`) go **before** the subcommand. The CLI reads shell environment variables (`JOB_RADAR_DB`, optional `FREEHIRE_API_TOKEN`) and does **not** auto-load `.env`.

## Common commands

```bash
# Preview queries without network requests or DB writes
uv run job-radar ingest --dry-run

# Collect postings from freehire into SQLite
uv run job-radar ingest
uv run job-radar ingest --search S01 --max-per-search 30

# Inspect collected jobs & stats
uv run job-radar jobs --relevance relevant --limit 20
uv run job-radar jobs --role staff --json
uv run job-radar stats

# Re-run local deterministic rules & generate report
uv run job-radar classify
uv run job-radar report

# Operational helpers
uv run job-radar backup data/backup.sqlite3
uv run job-radar diagnose --since 24h --format md
uv run job-radar worker --check
```

## Configuration files

- [`config/searches.yaml`](../config/searches.yaml): Search segments (`id`, `name`, `geography`, `seniority`, `category`, `queries`, optional `max_records`).
- [`config/profile.yaml`](../config/profile.yaml): Location, minimum base-pay, employment, and Germany-hybrid rules used by `src/job_radar/filtering/classifier.py` (role rules are built into the classifier).

## freehire API notes

- Endpoint: `GET https://freehire.me/api/v1/agent/jobs/search` ([freehire repo](https://github.com/strelov1/freehire), [API docs](https://freehire.me/docs/api)).
- Public personal, noncommercial reads require no API key.
- Pages are capped at 100 records (`offset + limit <= 10,000`), with client-side pacing and bounded retries honoring `Retry-After` (the dashboard worker also enables shared query caching).
- Geographic facets (`countries`, `regions`) combine via `OR`, not `AND`.
