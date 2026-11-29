# Legacy CLI, freehire ingestion and deterministic classifier

Read this guide before changing the independent Germany engineering CLI, freehire API client, normalization, ingestion pipeline, deterministic rules classifier, or quality reporting.

## Key modules

- `src/job_radar/cli.py`, `config.py`, `models.py` — `argparse` entry point, Pydantic `config.Profile`/search configuration, external wire schemas (retain unknown upstream fields) and `Classification`.
- `src/job_radar/api/client.py` — `FreehireClient`: fixed API origin, HTTP timeouts, pacing, retries, parameter/pagination validation.
- `src/job_radar/ingestion/normalize.py`, `pipeline.py` — HTML-to-text normalization, source/date mapping, raw JSON preservation, material content hashing, segment budgets, page transactions and run auditing.
- `src/job_radar/filtering/classifier.py` — pure deterministic `classify(job, profile)` rules, scores, evidence, reasons and `VERSION`.
- `src/job_radar/storage/repository.py`, `storage/migrations/` — SQLite lifecycle, forward-only migrations (`001_prelaunch.sql` onward), upserts, associations, classification versions and online backup.
- `src/job_radar/reporting/quality.py` — collection statistics, stratified sampling, shortlist and report generation.
- `config/searches.yaml`, `config/profile.yaml` — Germany engineering default segments and profile.

## Data flow

`cli` → validated configuration → `FreehireClient.pages()` → wire validation → `normalize()` → `Repository.upsert()` + `classify()` → classification storage → reports.

A page's job upserts, classifications and request/response audit metadata commit together. Each search segment gets an `ingestion_runs` entry; segments in one invocation share a batch ID, and run configuration is snapshotted. Classification and reporting operate on stored jobs without new API requests.

## Freehire API and ingestion invariants

- Source row isolation ([0114](../adr/0114-collection-isolation-and-evaluation-quality-guards.md)): validate envelope/filter/pagination guarantees before individual vacancies. Skip invalid rows, retain valid raw/typed alignment and advance by the original received row count even for all-invalid pages. Commit valid rows, safe rejected-index/count audits and cursors together; show partial coverage, never rejected payloads or raw validation errors. Database/processing faults still roll back the page.
- Collect only through `/api/v1/agent/jobs/search`; never substitute unfiltered `/jobs`.
- Check ignored parameters/values and pagination echoes before persisting a page. Respect the 100-row page bound, 10,000-result query bound, pacing and `Retry-After`.
- Geography facets OR together. Germany queries use country alone; Europe-remote queries use region plus remote mode. Parameter recognition does not certify accurate source metadata.
- Deduplicate by `public_slug`. Repeated retrieval must not add duplicate jobs. Material updates preserve `first_seen`; unchanged content advances `last_seen` without changing `last_updated`.
- Keep raw source JSON, posting/discovery dates and local observation dates separate. Never infer vacancy closure from search disappearance or a failed application URL.
- Preserve different-slug vacancies and uncertain cross-postings. Keep historical `job_search_matches` associations when a query changes.

## Legacy Germany engineering classifier invariants

- The legacy CLI and deterministic classifier remain completely independent of dashboard attendance, profiles and AI caches ([0068](../adr/0068-prelaunch-current-contract-and-schema.md), [0069](../adr/0069-current-results-and-recoverable-briefs.md)).
- Only confirmed target career levels can enter the relevant pool. Explicit Principal/Distinguished, people-management and primarily consulting/customer-advisory roles are excluded; a Lead title requires hands-on evidence.
- German hiring eligibility is `eligible`, `ineligible` or `unknown`. A generic Remote label does not establish eligibility. Preserve unknowns, keep Germany hybrid separate from relevant remote jobs and assume no relocation.
- Missing salary, seniority metadata or a preferred language must never automatically reject a job. Preserve salary currency/period and unspecified range kind; never invent amounts or combine base, bonus, equity and total compensation.
- Store decision reasons and evidence in `job_classifications`. Bump classifier `VERSION` for semantic rule changes, reclassify stored data and document the effect in `reports/`.
