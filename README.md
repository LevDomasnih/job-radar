# Job Radar

A small Python 3.12+ CLI for discovering engineering vacancies for a Germany-based Senior/Staff/Tech Lead candidate. It uses freehire's public agent search, SQLite and deterministic rules. No LLM, notifications, web UI, crawler, scheduler or deployment is included.

The actual experiment collected **232 unique vacancies**; two complete ingestion passes confirmed zero growth on unchanged results. After description-based rule corrections, **11 are preliminary relevant remote jobs**, 204 need review and 17 are irrelevant. The pool includes 137 Senior, 42 Staff, 21 Tech Lead, 26 unknown and 6 excluded title classifications. See [the quality report](reports/ingestion-quality.md), including 30 stratified sample reviews, 6 additional reviews, source checks and a 20-vacancy shortlist. Counts are snapshots, not assertions of continuing vacancy availability.

## Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then from this repository:

```bash
uv sync --frozen
uv run job-radar --help
uv run pytest -q
```

This VM's uv executable is `/home/agent/.local/bin/uv`; add that directory to PATH if needed. The committed `uv.lock` pins dependencies. Regular tests are offline, use mocked HTTP responses and temporary databases, and skip the optional live test.

## Run

```bash
uv run job-radar ingest --dry-run
uv run job-radar ingest
uv run job-radar ingest --search S01
uv run job-radar ingest --max-per-search 30
uv run job-radar stats
uv run job-radar jobs --role staff
uv run job-radar jobs --relevance relevant --limit 20
uv run job-radar jobs --role tech_lead --json
uv run job-radar classify
uv run job-radar report
uv run job-radar backup data/backup-$(date -u +%Y%m%dT%H%M%SZ).sqlite3
```

Run from the repository root. Global options precede the command:

```bash
uv run job-radar --db data/experiment.sqlite3 --search-config config/searches.yaml ingest
uv run job-radar --db data/experiment.sqlite3 stats
```

`--dry-run` prints queries without network requests or database writes. Ingest logs progress and writes a JSON run summary to stdout; any failed segment produces a nonzero exit code while successful segments remain durable. `classify` reprocesses stored jobs without contacting the API. `report` writes Markdown, machine-readable statistics and a local full-description review pack. The qualitative assessments in `reports/review-notes.json` and analysis in `reports/experiment-findings.md` are separately maintained evidence; a generated report does not manufacture manual review conclusions for new vacancies. The original sample is frozen by slug in `reports/review-sample.json`.

## Configuration and candidate profile

`config/searches.yaml` defines all ten requested segments. Germany searches send only `countries=DE`; Europe-remote searches send `regions=eu` and `work_mode=remote`. They never combine geography facets as an AND. Queries use title-field alternatives and documented categories; technology terms are not mandatory outside the Java-specific segment. Seniority facets use only senior/staff/lead and include unspecified metadata. Titles are classified independently and explicit Principal/Distinguished roles are rejected.

The bootstrap defaults are 60 discovery days, 20 rows per page, 30 retrieved records per segment and at least 1.1 seconds between request starts. This caps the initial experiment near 300 raw hits; it is not an exhaustive ingestion of every matching job. Multiple queries within a segment share its budget. Add a segment with a unique `SNN` ID, name, `germany` or `eu_remote` geography, seniority, categories and one or more queries; optional `max_records` overrides that segment's budget. Each OR query permits at most five alternatives. Upstream plain-word matching may drop trailing words, so multiword title alternatives are quoted. Quoted words are required in any order, not contiguous phrase matches.

`config/profile.yaml` records Germany employment, EUR 120–150k annual base preference, full-time preference and separate hybrid collection. Candidate context: roughly eight years of backend/distributed/platform engineering, Java/Spring/Python/SQL, PostgreSQL, Kafka/NATS, Kubernetes/Docker, high availability and architectural leadership. These are preferences, not required ingestion keywords. Deterministic specialization rules and fixed target career levels live in `filtering/classifier.py`; bump `VERSION` after changing their meaning, then run `classify` and regenerate the report.

Unknown seniority, German hiring or work mode remains available for review. Only a confirmed target title with engineering/domain ownership, Germany evidence and effective remote work can be `relevant`. Hybrid is a separate `germany_hybrid` opportunity. Stronger explicit description restrictions override source remote facets; local residence requirements still need checking against the candidate's city. No relocation is assumed. Different programming languages and missing salaries do not disqualify jobs. Salary ranges retain currency and period and are marked `unspecified` kind because freehire does not guarantee a base/bonus/TC discriminator. Bonus/equity/TC wording remains in raw descriptions; no amounts are estimated, converted or combined. Reported range-midpoint medians require at least three complete ranges with matching role/currency/period/kind, and are never called base-salary medians.

Authentication is optional for public personal noncommercial reads. The CLI reads environment variables directly; it does **not** automatically load `.env`:

```bash
# Optional: export FREEHIRE_API_TOKEN securely in your shell or secret manager.
export JOB_RADAR_DB=data/job-radar.sqlite3
```

See `.env.example`. Never add a token to configuration or Git. The client has a fixed HTTPS API origin, timeouts, paced requests, bounded exponential-backoff retries for transport errors/429/500/502/503/504, and numeric or HTTP-date Retry-After support. Arbitrary upstream error bodies and auth headers are not logged.

## Persistence and migrations

`data/job-radar.sqlite3` is the default local database and is excluded from Git, along with full-description review packs and backups. Raw API jobs are retained as JSON. Normalized descriptions are text, while raw HTML and unknown upstream fields remain intact in `raw_payload`. Source ATS IDs remain separate from the primary freehire `public_slug` identity. Posting date (`posted_at`), freehire discovery date (`source_created_at`), upstream modification date and local observation dates are distinct.

The schema contains `jobs`, `searches`, `job_search_matches`, `ingestion_runs`, `ingestion_pages`, versioned `job_classifications`, and `schema_migrations`. Classifications and raw source rows are separate. A material content hash drives insert/update/unchanged outcomes; counters and upstream last-seen/refreshed-update metadata do not trigger material changes. First-seen is stable, last-seen advances on repeat retrieval, and last-updated advances only on material changes. Repeated hits create one job and multiple search associations. Different slugs are never merged based only on title/company. Historical matches remain after query changes. Only an explicit source closure updates `closed_at`; disappearance or one failed URL check does not.

Ordered SQL files under `src/job_radar/storage/migrations/` are applied atomically on database open and recorded in `schema_migrations`. Use forward-only numbered migrations; do not edit an applied migration. Before changing schema, create a timestamped backup with the CLI, which uses SQLite's online backup API and refuses to overwrite an existing destination. WAL and foreign keys are enabled; page upserts, classifications and page audit rows commit together. Each run snapshots its effective search configuration. Interrupted hard crashes can leave a `running` audit record; committed earlier pages remain durable.

To validate a backup, open it through `Repository` or SQLite and run `PRAGMA integrity_check` and `PRAGMA foreign_key_check`. To restore, close all CLI writers, preserve the current database and any WAL sidecars, then copy the chosen backup to a **new** path and point `--db` at it first. Do not replace active files or delete persistent data without a separate deliberate operation. A tested local backup exists at `data/backup-2026-11-07.sqlite3`; neither it nor the live collected dataset is committed.

## Tests and verification

```bash
uv run --offline --frozen pytest -q
RUN_LIVE_API=1 uv run pytest -q -m live
uv build
```

Tests cover external parsing, query construction, ignored filters/values, Retry-After and backoff, transport/HTTP failures, pagination and boundaries, SQLite upserts, cross-search deduplication, source dates, changing descriptions, closure safety, classifier exclusions/geography/work modes, missing salary, versioned reclassification, migrations, backup reopen, report generation and an end-to-end repeated mock ingestion. The optional smoke test makes one real request and checks descriptions and metadata. Live ingestion ran twice over all ten segments plus twice over the refined S04 query; material-update behavior was tested in isolated fixtures, since no material update occurred live.

## Public API constraints and experiment limitations

The implementation was checked against the current [freehire API reference](https://freehire.me/docs/api) and [OpenAPI specification](https://freehire.me/openapi.yaml) on 7 November 2026. Only `GET /api/v1/agent/jobs/search` is used for collection; unfiltered `/jobs` is never a fallback. Pages are at most 100 rows and `offset + limit` at most 10,000. All returned schema, pagination echoes, ignored parameters and ignored values are checked before committing a page. Recognized filters do not certify accurate source enrichment: the report records 19 Europe-query associations with UK-only wire regions, conflicting country/work-model metadata, clipped aggregator bodies and stale application links. No ignored-parameter warning occurred live. Request parameters and metadata remain auditable in `ingestion_pages`.

Public unauthenticated reads are for personal noncommercial use. Check freehire's current licence/API plan before redistributing a dataset or offering a product. This repository commits aggregate findings and vacancy references, not the full collected database. Search discovery is bounded, dates can refresh, country facets can describe offices rather than allowed employment, and missing salary cannot establish compensation fit. The report does not claim market recall.

## Repository and future extension points

This is an independent Git repository at `/home/agent/infra/apps/job-radar`, on `codex/mvp`. No authenticated GitHub CLI, GitHub connection or token was available, so no remote was created. With your own authenticated GitHub session, create and push privately:

```bash
gh auth login
gh repo create job-radar --private --source=. --remote=origin --push
```

No VPS service was deployed and no application port is open. The CLI uses SQLite on demand; no Docker Compose service is necessary for this iteration. Deployment, notifications, automated applications, additional ATS crawlers and dashboards remain out of scope.

The API client, normalization, repository, deterministic classifier and reports have separate interfaces. A future AI evaluator can consume existing descriptions and save independently versioned assessments without changing ingestion; future notifications can consume reviewed relevant results. Establish employer/location evidence and a held-out labeled evaluation set before adding either. The current quality report recommends freehire as a useful bootstrap intake, not yet a sole trusted primary source for this candidate.
