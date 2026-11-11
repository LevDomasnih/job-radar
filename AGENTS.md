# Job Radar: project guide for agents

## Purpose and scope

Maintain a Python CLI that discovers, persists and deterministically filters freehire vacancies for a Germany-based engineer with approximately eight years of experience. Target levels are Senior Software Engineer, Staff Software Engineer and hands-on Tech Lead. Backend, distributed systems, platform and infrastructure ownership are preferred; Java/Spring, Python, SQL, PostgreSQL, NATS/Kafka and Kubernetes/Docker are background preferences, not universal search requirements.

The application now includes an authenticated multi-user dashboard, configurable criteria/weights, account-owned encrypted credentials, budgeted AI evaluation, a company/product evidence library, Telegram run digests and private bot commands. Preserve the CLI and the small Python/SQLite architecture. Web and a single durable worker run through Docker Compose. Private deployments use loopback; production uses authenticated HTTPS through the independent Caddy infrastructure. Automatic applications, scheduling and VM-hosted web crawlers remain outside the implemented scope; optional company research uses bounded OpenRouter server-side search.

## Structure and responsibilities

| Path | Responsibility |
| --- | --- |
| `src/job_radar/cli.py` | `argparse` entry point; legacy CLI, dashboard server, worker, account provisioning and password recovery. |
| `src/job_radar/config.py` | Pydantic search/profile configuration and API query construction. |
| `src/job_radar/platform/models.py` | User settings, extendible criteria, validated assessments, semantic hashes and local weighted ranking. |
| `src/job_radar/platform/security.py` | Argon2 passwords, token digests and tenant/purpose-bound Fernet credentials. |
| `src/job_radar/platform/store.py` | Account-owned persistence, sessions, invitations, queue claims and atomic cost reservations. |
| `src/job_radar/platform/evaluation.py` | OpenRouter-only Jev/text adapters, source validation, independent screening/final cache keys and rules baseline. |
| `src/job_radar/platform/provider_protocol.py` | Bounded OpenRouter transport/JSON parsing and fixed content-free diagnostics. |
| `src/job_radar/platform/providers.py` | Reviewed OpenRouter model allowlist, price ceilings and strict schema normalization. |
| `src/job_radar/platform/development.py` | Explicit, transactional .env test-account bootstrap; owned identity and development guards. |
| `src/job_radar/platform/service.py` | Personal inbox, cached evaluation pipeline and durable Telegram delivery. |
| `src/job_radar/platform/queue.py` | Offline per-account queue planning, posting-age policy, decaying backlog priority and carried evaluation shares. |
| `src/job_radar/platform/companies.py` | Shared source-company registry, typed observations/products, expiry, private overlays and job associations. |
| `src/job_radar/platform/company_ratings.py` | Bounded Indeed/Comparably/Levels.fyi search, profile identity and quoted metric/pay validation. |
| `src/job_radar/platform/research_sources.py` | Bounded discovery, private excerpt reuse and tool-free extraction provenance. |
| `src/job_radar/platform/company_research.py` | Budgeted official/review research orchestration, per-source cache, atomic staged publication and owned attempts. |
| `src/job_radar/platform/telegram.py` | Pure escaped Telegram HTML, bounded message pages, safe links and complete summaries. |
| `src/job_radar/platform/bot.py` | Private command authorization, per-bot polling/cursors, atomic run/reply intents and web-entrypoint listener lifecycle. |
| `src/job_radar/platform/worker.py` | Exclusive single-worker lock, heartbeat, run processing and interruption handling. |
| `src/job_radar/web/` | FastAPI routes, authenticated server-rendered Jinja templates and local static assets. |
| `src/job_radar/web/static/theme.css`, `app.css`, `fonts/`, `icons.svg` | Monochrome tokens, responsive components, bundled OFL console typography and local SVG icons. |
| `src/job_radar/web/templates/_components.html` | Decorative icons and presentation-only status/score color macros. |
| `visuals/` | Adapted personal-infra visual guide and local reference using the real application CSS. |
| `compose.yaml`, `Dockerfile` | Unprivileged web/worker services, loopback binding, health checks and persistent data. |
| `compose.public.yaml` | Production HTTPS origin/hosts/cookies and web-only `proxy` network alias; removes the host port. |
| `compose.development.yaml`, `scripts/develop.sh` | Branch-specific Compose projects, images and data; loopback-only development. |
| `.github/workflows/` | Offline PR checks and main-push request to the VM's restricted production release entrypoint. |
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
| `users`, `sessions`, `invitations`, `login_attempts` | Invite-only identities, hashed sessions, single-use invitations and login throttling. |
| `user_settings`, `user_secrets` | Account profiles/rubrics/weights and owner/purpose-bound encrypted provider credentials. |
| `user_jobs`, `company_evidence` | Private shortlist states, notes, labels, overrides and sourced employer context. |
| `evaluations` | Account/job semantic cache, assessment result, configuration snapshot and originating run. |
| `app_runs`, `usage_ledger`, `worker_state` | Durable work, progress, atomic cost reservations/usage and worker heartbeat. |
| `deliveries`, `notified_jobs` | Durable Telegram intents, accepted-page checkpoints and per-account notification deduplication. |
| `telegram_bot_state`, `telegram_command_accounts`, `telegram_command_updates` | Per-bot cursors/readiness, account/controller bindings and durable deduplicated command/reply intents. |
| `run_results` | Owner-scoped run snapshots, including cached/pending assessments and digest-only selections. |
| `companies`, `company_aliases` | Public source employer identities, administrator-confirmed websites/aliases and non-inheriting parent links. |
| `company_observations`, `company_products` | Versioned public research (`owner_id IS NULL`) or private account overlays, dated sources, raw metrics and expiry. |
| `company_source_checks` | Shared source outcomes/profile links and positive/seven-day missing-result cache, without account/run attribution. |
| `company_job_links`, `company_research_attempts` | Private employer/product associations and single-attempt, owner/run-scoped research history. |

## Account and side-effect invariants

- Share vacancy/source data, source employer identities and accepted public official-site and explicitly supported review/pay research only. Keep legacy company_evidence, manually supplied observations/products, job associations, settings, assessments, notes, overrides, research attempts/bills, runs, usage and deliveries account-owned. Never promote private evidence into public facts. Administrators manage accounts and shared company identity, never another user's private workspace. Public catalog seeding includes every source employer, independently of private shortlist activity. See [0017](docs/0017-company-product-evidence-library.md).
- Keep credentials write-only in the dashboard. Store encrypted values with authenticated owner/purpose binding; keep `data/master.key` persistent, 0600 and out of Git/images/logs. Back up the key with the database. Never echo upstream bodies, credential values or exception URLs.
- Development `.env` credentials are imported only by the opt-in tools container/CLI, never normal startup or production. Require private development mode, `.development` DB/key paths, mode 0600, ownership mapping and no active work. Never overwrite/adopt normal users. Preserve blank/unchanged tokens; password/email changes revoke only managed-user sessions. Do not source `.env` as shell code or interpolate secret values. See [development credentials](docs/development-credentials.md).
- OpenRouter is per account, not a shared environment fallback. Keep fixed origins, reviewed explicit model choices, schema validation, safe errors, reservations and no automatic paid retries. Text routing requires supported parameters and price ceilings. There is no AI provider selector or direct-provider credential fallback; use screening modes rules/jev/llm. Migration 003 normalizes current settings/queued work and preserves historical snapshots and retired ciphertext. Evaluator v2 marks earlier assessments stale without starting work. Real API calls require an explicit pilot, not routine tests.
- Every dashboard mutation requires CSRF and an allowed origin. Account creation is by invitation or the server CLI. Disable API docs and access logs that could expose invite URLs. Use Secure cookies and configured Host/public-origin values behind public HTTPS.
- Validate built-in evidence gates: company ratings need legacy account-supplied employer sources or library evidence of the matching field (engineering/career/compensation/prestige). Generic descriptions, size and overall employee ratings cannot establish those dimensions. General library facts cannot confirm vacancy eligibility. Product evidence is company-wide unless privately associated with the role; never inherit parent claims or rate an unnamed client as its recruiter. Compensation needs annual base pay in the target currency; p0 alone cannot confirm eligibility. Unconfigured product interests are dormant in score coverage unless manually overridden. Jev is preliminary: the text stage verifies/corrects findings. Only evidenced unmet requirements meeting reject_threshold skip that paid stage, without forcing rejection.
- Company research uses only the account OpenRouter key and selected research model. At most four requests/two searches per action: official discovery/extraction, then selected Indeed/Comparably/Levels.fyi discovery/extraction together. Discovery uses six results per scope, requires exactly one reported search, and has no structured-output contract; tool-free extraction uses only its bounded citation excerpts. Pin Exa, one tool step/use/request, 2,000 characters/result; never fetch arbitrary URLs from the VM. Validate returned citation excerpts and employer profile identity. Keep numeric Indeed ratings on 1–5 and Comparably on 0–100; do not convert letter grades/eNPS/ranks. Unstructured metrics and Levels.fyi compensation remain contiguous quotes with null numeric metadata. Migration 009 preserves full bounded salary citation context (including title/headings/qualifiers) in text and source_context, displayed and included in evaluation. Legal-name shortening requires the exact full employer in profile metadata plus a matching primary website; reject individual-review URLs/bodies, attribution across clauses/paragraphs and unresolved parent/subsidiary identity. Every public workplace metric requires an explicit nonzero sample of reviews/ratings in its quoted aggregate block. The complete review excerpt must reduce to accepted aggregate blocks and approved identity metadata; unknown prose is never silently discarded. Group all citations before filtering: differing title/body copies for one URL are no usable evidence; identical copies may deduplicate. Keep the entire body/title bounded; unknown review-title qualifiers are no usable evidence. Automatic review scopes use a bounded English geographic/functional vocabulary; unsupported context/scopes produce no usable evidence, while private scopes remain unrestricted. Related-entity context, explicit employer exclusions and contradictory profile ownership veto acceptance even with a matching title, slug or website. A bounded marker is attached only by library serialization; evaluation must not slice these typed JSON sources or drop trailing salary qualifiers. Preserve pay kind/currency/role/geography; company reports never disclose vacancy pay. Validate scopes/counts/dates against the quote, preserve independent sources and unknowns. See [0018](docs/0018-employer-review-and-pay-sources.md).
- Publish each research stage atomically after live account/run/toggle/website/source-selection checks; preserve earlier accepted stages and charges if a later request fails. Clear source checks on an administrator website correction. Reuse shared positive and seven-day missing/unavailable outcomes across accounts, with no payer/run metadata in shared checks. Empty results after a confirmed bounded search, including a wholly empty review source list, complete normally and never reduce scores or block job verification. Partially missing source blocks remain invalid while independently accepted sources survive. After official identity/envelope checks, reject individual unsupported facts/products without discarding independent accepted items. Expand official fact/product quotes to their complete bounded source clause, preserving negation and qualifiers. Attach the full bounded excerpt/title as official observation source_context only in the adapter; never accept model-generated context. Reject negated product offerings, quotes spanning highlight ellipses or ending in incomplete list prefixes. Attribute malformed target citations independently of unrelated hits; preserve good sources, mark affected sources invalid/ambiguous and never cache malformed discovery snapshots as missing. Category headings alone are not named product descriptions; ambiguous brands on competing domains need confirmation. Known profiles with unusable metrics are insufficient, not absent. Failed/partial/interrupted/budget work requires explicit retry; invalid/ambiguous sources can be retried explicitly, recent misses are reused. Research budgets remain inside overall caps; include search/context reservations, retain missing/ambiguous costs, and never replay paid calls after restart. Existing automatic enrichment stays off unless enabled.
- Provider responses are bounded to 2 MiB wire and decoded bytes; gzip/deflate expansion must be limited inside the decoder, never after HTTPX materializes it. Request identity encoding and reject unsupported/truncated encodings. Ignore malformed optional Retry-After metadata before accounting. JSON has a maximum of 64 levels; provider responses use strict UTF-8 and reject duplicate keys/non-finite numbers. Accept only a complete JSON object or standalone JSON fence, never salvaged fragments or repaired claims. Refuse redirects and close streamed responses on every path. Keep existing timeouts; do not claim an absolute wall-clock bound. Migration 010 adds private usage-ledger diagnostics, scoped by owner/run, with fixed codes/counts/schema-owned names and restricted provider references only. Never store upstream bodies, arbitrary keys/error strings, prompts, headers or credential values there. Migration 012 preserves product source_context through storage, dashboard and bounded evaluation serialization; never slice its JSON or omit title/paragraph qualifiers. Exclude legacy public official facts/products lacking context from AI evidence until refreshed, while preserving rows/history and private overlays. Evaluator 3.3/screening 2.3 strengthen product status/ownership/availability checks without starting paid work. Migration 011 keeps bounded unverified search excerpts private to account/company/scope for one day, keyed by captured identity/search configuration, never shared as evidence. Explicit failed-extraction retries may reuse excerpts without a new search; never automatically replay failed work. Recheck authorization before discovery/extraction and under cache/publication writes. Diagnostics include fixed schema paths/error types, schema hashes and stage/cache state, never input values. Official extraction restricts origin/source URLs to its excerpts and uses a compact schema, deriving numeric headcounts only from complete source clauses. See [0020](docs/0020-staged-company-research.md). Contract failures stop additional paid stages; source evidence rejection can leave independent sources usable. Preserve known charges and uncertain reservations, do not replay paid work. See [0019](docs/0019-provider-contracts-and-private-diagnostics.md).
- Persist Jev screening separately in evaluations under screening_key with screening_config. The key excludes text model, summaries, weights and budgets. Keep final history under evaluation_key. Bump both SCREENING_VERSION and EVALUATOR_VERSION for screening prompt/validation changes; final-only changes bump EVALUATOR_VERSION. Never reuse a different tenant’s screening.
- Cache by semantic inputs and evaluator/model/rule versions, not weights. Preserve separate user corrections and retain assessment/configuration history. Weight changes must not make paid calls.
- Plan evaluation and offline estimates through the same account-owned queue. Prefer valid non-future posting dates, otherwise label first-seen age as approximate; never rejuvenate postings from source creation, last-seen or updates. Default fresh window 14 days, automatic limit 60 days, older/saved share 20%; borrow idle slots and carry shares across completed automatic evaluations for small/budget-limited runs. Saved jobs bypass age only; dismissed, snoozed and explicitly source-closed jobs are deferred. Explicit single-job evaluation bypasses queue deferral. Preserve age-deferred jobs and histories, exclude them from eligible pending counts, and never infer closure or change match scores from age. Queue settings must not invalidate either AI cache. See [0016](docs/0016-recency-aware-evaluation-queue.md).
- Reserve estimated cost atomically before paid requests; account for thinking output and retain reservations on ambiguous failures. Budgets are application estimates, not provider billing guarantees. Do not automatically replay paid calls or uncertain Telegram sends.
- Distinguish job-local `JobAssessmentError` from systemic `ProviderError`. Continue distinct jobs after invalid assessments, keep failed jobs pending with safe run-snapshot errors and retained Jev screening, and stop after three consecutive failures. Stop immediately on credential/credit/route/rate-limit/network/service errors, including unusable provider envelopes and HTTP-200 error bodies. Preserve valid reported costs even when token counters are unavailable or HTTP status is non-200. Never retry the failed job automatically or discard known charges; retain uncertain reservations. See [0015](docs/0015-isolate-assessment-failures.md).
- Keep automatic exclusion off until evaluated on reviewed cases. Unknown, malformed, timed-out and budget-deferred work stays pending/reviewable. Provider confidence and evidence provenance are not verified accuracy.
- Keep run snapshots independent of evaluation origin IDs and current weights. Scope reads/writes through the run owner. Preserve only validated local run destinations through login. Web command links and worker digests use the same deployment origin; development IDs must never link to production.
- Render escaped Telegram HTML and complete summaries across bounded pages. Checkpoint accepted pages; mark jobs notified only at their final page. Retry the original delivery explicitly without generating another digest. Preserve old plain-text payloads; never replay uncertain sends without acknowledgement. See [Telegram digests](docs/telegram-digests.md).
- Private bot commands are opt-in and authorize current active accounts by bot token + positive private controller ID. Fail closed on ambiguous routing. Never enable polling for the same bot in multiple deployments. Persist offset, command, run and reply intent atomically; enforce active-run and cooldown guards. Ignore stale/forwarded/group/edited commands. Recheck binding before replies, never replay uncertain replies, preserve existing webhooks. The listener owns a separate connection and exclusive `.telegram.lock` under `job-radar serve`; join it completely before releasing that lock. Stop web before checking active work during deployment, then stop worker: this drains command acceptance before the guard check. Workers do not poll. See [commands](docs/telegram-commands.md).
- Own one durable worker per database. On restart, interrupt active runs rather than replaying them. Keep delivery intent/status durable; acknowledge possible duplicates before uncertain retries.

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
# Optional local browser flow after installing Chromium:
RUN_BROWSER=1 uv run pytest -q -m browser
```

For relevant code changes, run the affected tests and required checks. Routine documentation edits need link/content checks, not live ingestion. AI and Telegram tests use mock transports; never consume real account credits or send messages as a routine test. Dashboard usage is in [docs/dashboard.md](docs/dashboard.md). Tests use mocks and temporary databases. A live smoke test is explicit: `RUN_LIVE_API=1 uv run pytest -q -m live`. Packaging check: `uv build`.

A real ingestion changes local observations and consumes public API requests; use it when validating ingestion behavior, not as a documentation check. Never overwrite a backup destination. Migration and restore procedures are in [docs/operations.md](docs/operations.md).

## Branches, review and deployment

UI follows [visuals/design-guide.md](visuals/design-guide.md): dark monochrome surfaces, local console fonts, white primary actions, and green/yellow/red only for meaningful states. Color must supplement explicit labels/numbers and must not change ranking semantics. Unknowns remain gray and unscored. Keep font licenses, mobile account/logout access, focus/skip navigation, responsive forms and independently scrolling tables. Do not introduce CDNs or a frontend build pipeline for presentation changes.

- Work on `codex/*` development branches and merge through pull requests into `main`. Never develop in `/opt/job-radar/current`; it points to an immutable release snapshot.
- Use `sudo ./scripts/develop.sh` for a branch container stack. Do not copy production data, encryption keys or account credentials into development. Choose `JOB_RADAR_DEV_PORT` for simultaneous stacks.
- Before merging, run a thorough **subscription-authenticated Codex** review covering fault tolerance, security, tenant boundaries, interfaces, persistence/migrations and deployment. Use the existing ChatGPT login; never provision an AI API key or API-billed review action. Fix blocking findings and review the final exact head. Record the report using personal-infra's `scripts/record-codex-review.py`; this uses GitHub only to publish metadata.
- PR checks and the `codex-review` status must pass on the exact PR head. Production validates every new first-parent main commit against its merged PR, head review and latest successful PR check workflow before building anything. GitHub's current private-repository plan does not support branch protection: production rejects bypasses, but GitHub's merge button is not protected. The repository owner and existing GitHub credential are trusted administrators.
- Production deployment is triggered by a push to `main`. The VM uses a root-owned guard from personal-infra, not PR code on a self-hosted runner. Only web joins `proxy`; worker stays on its private project network. Trust forwarded headers only from configured proxy CIDRs; no wildcard trust.
- Keep the database and master key in the original ignored `data/`; releases mount that directory. The deployer refuses to interrupt queued/active runs, backs up DB+key before replacement and waits for both services. It does not restore data automatically after a failed migration. See [deployment](docs/deployment.md).

## Documentation conventions

- Keep `README.md` brief and user-facing. Put extended instructions in `docs/usage.md` and `docs/operations.md`.
- Keep this file focused on structure, interfaces, invariants and maintenance workflow. Update the map when responsibilities move.
- Record significant design decisions as `docs/NNNN-short-kebab-case-name.md` using the next unused four-digit number. Include status, date, context, decision and consequences. Describe implemented decisions honestly; label proposals as proposed.
- Keep [docs/index.md](docs/index.md) current. Supersede a changed decision with a linked new record; retain the old record as history.
- Keep experiment counts and evidence in `reports/`, linked from docs. Do not hardcode changing counts in the README or present calibration results as independent validation or market recall.
