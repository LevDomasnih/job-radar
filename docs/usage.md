# Usage

For the dashboard, user accounts, AI credentials and Telegram configuration, see [Dashboard](dashboard.md). The commands below remain available for source ingestion and the legacy deterministic reports. Personal AI rankings are shown in the dashboard and its JSON export.

## Installation

Use Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root:

```bash
uv sync --frozen
uv run job-radar --help
```

The committed `uv.lock` pins dependencies. On the current VM, uv is installed at `/home/agent/.local/bin/uv`; add its directory to PATH if necessary.

## Collect and inspect jobs

```bash
uv run job-radar ingest --dry-run
uv run job-radar ingest
uv run job-radar ingest --search S01
uv run job-radar ingest --max-per-search 30
uv run job-radar jobs --relevance relevant --limit 20
uv run job-radar jobs --role staff
uv run job-radar jobs --role tech_lead --json
uv run job-radar stats
```

`--dry-run` prints queries without network requests or database writes. Ingestion logs progress and prints JSON run summaries. If a segment fails, the command returns a nonzero exit code; completed page transactions and other successful segments remain durable.

Global options go **before** the command:

```bash
uv run job-radar --db data/experiment.sqlite3 --search-config config/searches.yaml ingest
uv run job-radar --db data/experiment.sqlite3 stats
```

The default database is `data/job-radar.sqlite3`. Source vacancies can match several searches but are stored once per freehire slug. Different slugs remain distinct, including uncertain cross-postings. The database and backups are local and excluded from Git.

## Reclassify and report

```bash
uv run job-radar classify
uv run job-radar report
```

`classify` applies the current deterministic rules to stored jobs without API calls. `report` writes `reports/ingestion-quality.md`, a matching statistics JSON file and, by default, `data/review-pack.json` with full descriptions and classifier evidence. A custom `--output` changes the report location; the review pack is placed under `data/` beside the report directory's parent.

Report generation reads separately maintained evidence beside the output file: `review-notes.json`, `experiment-findings.md` and the optional frozen `review-sample.json`. It does not create new qualitative assessments or certify that newly collected jobs have been reviewed. See the [quality report](../reports/ingestion-quality.md) for the recorded experiment.

`relevant` means a preliminary target-level engineering opportunity with supporting Germany and remote evidence. `possibly_relevant` includes unresolved cases and separately collected Germany hybrid roles. A retained case is not a verified useful job. Confirm employer identity, actual employment terms and mandatory office attendance before treating a listing as an eligible offer.

## Search configuration

[config/searches.yaml](../config/searches.yaml) defines ten initial segments covering Senior backend/platform/Java/distributed systems, Staff software/platform and technical leadership. Defaults are 60 discovery days, 20 records per page, up to 30 retrieved records per segment and at least 1.1 seconds between request starts. This is a bounded discovery experiment, not an exhaustive search.

To add a segment, provide:

| Field | Meaning |
| --- | --- |
| `id` | A unique `SNN` ID. |
| `name` | Human-readable search focus. |
| `geography` | `germany` or `eu_remote`. |
| `seniority` | `senior`, `staff` or `lead`; unspecified source seniority is also included. |
| `category` | List of supported API specialization facets. |
| `queries` | One or more title queries, each with at most five uppercase `OR` alternatives. |
| `max_records` | Optional per-segment retrieval budget override. |

Multiple queries share a segment's budget. Technology terms are not required everywhere; only the Java-specific segment requires Java/Spring title terms. Plain-word matching can drop trailing words, so multiword alternatives are quoted. Quotes require all words in any order, not a contiguous phrase.

Germany searches send only `countries=DE`. Europe-remote searches send `regions=eu` and `work_mode=remote`. Geography facets widen one another through OR; adding country and region does not narrow to their intersection. The classifier checks Germany evidence separately.

## Profile and classification

[config/profile.yaml](../config/profile.yaml) contains Germany employment, a EUR 120,000 minimum annual base preference, full-time preference and separate hybrid collection. The candidate's backend/distributed/platform background informs priorities without making a language or technology mandatory.

Title, engineering scope, location and description rules live in `src/job_radar/filtering/classifier.py`. Explicit Principal/Distinguished and primarily management, consulting or customer-advisory roles are excluded. Lead titles require hands-on evidence; unknown levels and eligibility remain available for review. Explicit work-model restrictions in descriptions can override source remote facets while retaining the original source fields. No relocation is assumed.

Missing salary does not disqualify a job. Ranges preserve original currency and period and have an `unspecified` kind because the API does not guarantee base-pay identification. No compensation is estimated, converted or combined with bonus/equity. Reported median range midpoints require at least three complete ranges with the same role, currency, period and kind; they are not median base salaries.

## Environment and public API

The CLI reads environment variables directly; it does **not** automatically load `.env`. See [.env.example](../.env.example).

- `JOB_RADAR_DB`: optional default database path.
- `FREEHIRE_API_TOKEN`: optional Bearer token. Public personal, noncommercial reads do not require a key. Keep tokens in your shell or secret manager, outside Git and logs.

Collection uses `GET https://freehire.me/api/v1/agent/jobs/search` with full HTML descriptions. The client has timeouts, pacing and bounded exponential-backoff retries for transport failures and HTTP 429/500/502/503/504, honoring numeric or HTTP-date Retry-After. It checks response schemas, ignored parameters/values and pagination echoes before committing a page. Pages are limited to 100 records and `offset + limit` to 10,000.

The [API reference](https://freehire.me/docs/api) and [OpenAPI specification](https://freehire.me/openapi.yaml) were checked for the implementation on 7 November 2026. Recheck them when changing integration behavior. Recognized filters do not guarantee accurate enrichment: the [experiment findings](../reports/experiment-findings.md) record conflicting locations/work models, clipped descriptions, stale links and Europe queries returning non-EU wire regions. Posting dates and discovery dates are stored separately; the freshness window uses discovery dates.

Check freehire's current licence and API-plan terms before redistribution or product use. The Git repository contains aggregate findings and vacancy references, not the full collected database.
