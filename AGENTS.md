# Job Radar: project guide for agents

## Purpose and scope

Maintain a Python CLI that discovers, persists and deterministically filters freehire vacancies for a Germany-based engineer with approximately eight years of experience. Target levels are Senior Software Engineer, Staff Software Engineer and hands-on Tech Lead. Backend, distributed systems, platform and infrastructure ownership are preferred; Java/Spring, Python, SQL, PostgreSQL, NATS/Kafka and Kubernetes/Docker are background preferences, not universal search requirements.

This iteration has no LLM integration, notifications, dashboard, application automation, extra crawlers or deployed service. Preserve the small, single-process architecture. Follow the user's current task when changing scope.

## Structure and responsibilities

| Path | Responsibility |
| --- | --- |
| `src/job_radar/cli.py` | `argparse` entry point; dispatches ingest, jobs, stats, classify, report and backup. |
| `src/job_radar/config.py` | Pydantic search/profile configuration and API query construction. |
| `src/job_radar/models.py` | External wire schemas and the internal `Classification` result. Unknown upstream fields are retained. |
| `src/job_radar/api/client.py` | `FreehireClient`: fixed API origin, HTTP timeouts, pacing, retries, validation and pagination. |
| `src/job_radar/ingestion/normalize.py` | HTML-to-text normalization, source/date mapping, raw JSON preservation and material content hashing. |
| `src/job_radar/ingestion/pipeline.py` | Segment budgets, run auditing, page transactions, upserts and classification. |
| `src/job_radar/filtering/classifier.py` | Pure deterministic `classify(job, profile)` rules, scores, evidence, reasons and `VERSION`. |
| `src/job_radar/storage/repository.py` | SQLite lifecycle, migrations, upserts, associations, classification versions and online backup. |
| `src/job_radar/storage/migrations/` | Ordered, forward-only SQL migrations. |
| `src/job_radar/reporting/quality.py` | Collection statistics, stratified sampling, shortlist and report generation. |
| `config/searches.yaml` | Ten initial segments plus freshness, paging, pacing and collection budgets. |
| `config/profile.yaml` | German employment, salary and full-time preferences; separate hybrid collection. |
| `tests/` | Mocked API, classifier, storage, configuration, CLI and pipeline tests; opt-in live smoke test. |
| `data/` | Ignored local SQLite files, backups and full-description review packs. |
| `reports/` | Generated quality reports and separately maintained review evidence. |
| `docs/` | Detailed usage, operations, index and numbered design decisions. |
| `README.md` | Brief, user-friendly introduction and quick start. |
| `pyproject.toml`, `uv.lock` | Python 3.12+, CLI packaging and reproducible dependencies. |

## Data flow and storage

`cli` → validated configuration → `FreehireClient.pages()` → wire validation → `normalize()` → `Repository.upsert()` + `classify()` → classification storage → reports.

A page's job upserts, classifications and request/response audit metadata commit together. Each search segment gets an `ingestion_runs` entry; segments in one invocation share a batch ID. Run configuration is snapshotted. Classification and reporting can operate on stored jobs without new API requests.

| SQLite entity | Meaning |
| --- | --- |
| `jobs` | One source vacancy per freehire `public_slug`, normalized fields and original job JSON. |
| `searches` | Latest configuration for each segment ID. |
| `job_search_matches` | Persistent many-to-many discovery history; matches can overlap. |
| `ingestion_runs` | Configuration, status, request counts, record outcomes and errors per segment/run. |
| `ingestion_pages` | Exact request parameters, response metadata and record counts for committed pages. |
| `job_classifications` | Results keyed by `(job_id, classifier_version)`. Same-version reprocessing replaces that version's result. |
| `current_classifications` | View selecting the most recently classified result for each job. |
| `schema_migrations` | Applied SQL migration filenames and timestamps. |

## Invariants to preserve

- Collect only through `/api/v1/agent/jobs/search`; never substitute unfiltered `/jobs`.
- Check ignored parameters/values and pagination echoes before persisting a page. Respect the 100-row page and 10,000-result query bounds, pacing and Retry-After.
- Geography facets OR together. Germany queries use country alone; Europe-remote queries use region plus remote mode. Parameter recognition does not certify accurate source metadata.
- Deduplicate by `public_slug`. Repeated retrieval must not add jobs. Material updates preserve first-seen; unchanged content advances last-seen without changing last-updated.
- Keep raw source JSON, posting/discovery dates and local observation dates separate. Do not infer closure from search disappearance or a failed application URL.
- Preserve different-slug vacancies and uncertain cross-postings. Keep historical associations when a query changes.
- Only confirmed target career levels can enter the relevant pool. Explicit Principal/Distinguished, people-management and primarily consulting/customer-advisory roles are excluded. A Lead title needs hands-on evidence.
- German hiring eligibility is `eligible`, `ineligible` or `unknown`. A generic Remote label does not establish it. Preserve unknowns; keep Germany hybrid separate from relevant remote jobs and assume no relocation.
- Missing salary, seniority metadata or a preferred language must not automatically reject a job. Preserve salary currency/period and unspecified range kind; never invent amounts or combine base, bonus, equity and total compensation.
- Store decision reasons and evidence. Bump classifier `VERSION` for semantic rule changes; reclassify stored data and document their effect.
- Keep credentials, SQLite data, backups and full-description review packs out of Git. Do not print auth headers or delete persistent data, backups or unrelated resources.

## Working commands

Run from the repository root with `uv`. On the current VM it is also available at `/home/agent/.local/bin/uv`.

```bash
uv sync --frozen
uv run job-radar ingest --dry-run
uv run --offline --frozen pytest -q
```

For relevant code changes, run the affected tests and required checks. Routine documentation edits need link/content checks, not live ingestion. Tests use mocks and temporary databases. A live smoke test is explicit: `RUN_LIVE_API=1 uv run pytest -q -m live`. Packaging check: `uv build`.

A real ingestion changes local observations and consumes public API requests; use it when validating ingestion behavior, not as a documentation check. Never overwrite a backup destination. Migration and restore procedures are in [docs/operations.md](docs/operations.md).

## Documentation conventions

- Keep `README.md` brief and user-facing. Put extended instructions in `docs/usage.md` and `docs/operations.md`.
- Keep this file focused on structure, interfaces, invariants and maintenance workflow. Update the map when responsibilities move.
- Record significant design decisions as `docs/NNNN-short-kebab-case-name.md` using the next unused four-digit number. Include status, date, context, decision and consequences. Describe implemented decisions honestly; label proposals as proposed.
- Keep [docs/index.md](docs/index.md) current. Supersede a changed decision with a linked new record; retain the old record as history.
- Keep experiment counts and evidence in `reports/`, linked from docs. Do not hardcode changing counts in the README or present calibration results as independent validation or market recall.
