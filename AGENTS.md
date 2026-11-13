# Job Radar: project guide for agents

## Purpose and scope

Maintain a Python CLI that discovers, persists and deterministically filters freehire vacancies for a Germany-based engineer with approximately eight years of experience. Target levels are Senior Software Engineer, Staff Software Engineer and hands-on Tech Lead. Backend, distributed systems, platform and infrastructure ownership are preferred; Java/Spring, Python, SQL, PostgreSQL, NATS/Kafka and Kubernetes/Docker are background preferences, not universal search requirements.

The application now includes an authenticated multi-user dashboard, configurable criteria/weights, account-owned encrypted credentials, budgeted AI evaluation, a company/product evidence library, Telegram run digests and private bot commands. Preserve the CLI and the small Python/SQLite architecture. Web and a single durable worker run through Docker Compose. Private deployments use loopback; production uses authenticated HTTPS through the independent Caddy infrastructure. Automatic applications, scheduling, company web research and web crawlers are outside the implemented scope. Vacancy processing uses supplied posting text and account-owned manual company notes only.

## Structure and responsibilities

| Path | Responsibility |
| --- | --- |
| `src/job_radar/cli.py` | `argparse` entry point; legacy CLI, dashboard server, worker, account provisioning and password recovery. |
| `src/job_radar/config.py` | Pydantic search/profile configuration and API query construction. |
| `src/job_radar/platform/models.py` | User settings, extendible criteria, validated assessments, semantic hashes and local weighted ranking. |
| `src/job_radar/platform/job_states.py` | Personal application status labels, automatic deferrals and historical view/lane compatibility. |
| `src/job_radar/platform/security.py` | Argon2 passwords, token digests and tenant/purpose-bound Fernet credentials. |
| `src/job_radar/platform/accounts.py` | Public pending registration, administrator admission, first-admin setup and deliberate identity linking. |
| `src/job_radar/platform/google_auth.py` | Optional Google authorization-code identity, PKCE/state/nonce, bounded JWT/JWK verification. |
| `src/job_radar/platform/sessions.py` | Logical browser devices, inactivity/absolute limits, hashed token rotation and family revocation. |
| `src/job_radar/platform/connections.py` | Explicit bounded OpenRouter/Telegram metadata checks without generations or messages. |
| `src/job_radar/platform/store.py` | Account-owned persistence, sessions, operator bootstrap, queue claims and atomic cost reservations. |
| `src/job_radar/platform/evaluation.py` | OpenRouter-only Jev/text adapters, source validation, independent screening/final cache keys and rules baseline. |
| `src/job_radar/platform/compensation.py` | Comparable annual base-pay targets and separate bonus/equity interpretation instructions. |
| `src/job_radar/platform/provider_protocol.py` | Bounded OpenRouter transport/JSON parsing and fixed content-free diagnostics. |
| `src/job_radar/platform/providers.py` | Reviewed OpenRouter model allowlist, price ceilings and strict schema normalization. |
| `src/job_radar/platform/development.py` | Explicit, transactional .env test-account bootstrap; owned identity and development guards. |
| `src/job_radar/platform/service.py` | Personal inbox, cached evaluation pipeline and durable Telegram delivery. |
| `src/job_radar/platform/queue.py` | Offline per-account queue planning, posting-age policy, decaying backlog priority and carried evaluation shares. |
| `src/job_radar/platform/companies.py` | Shared source-company directory, private labels/rating marks, sourced observations/products, expiry, job associations and read-only historical research. |
| `src/job_radar/platform/telegram.py` | Pure escaped Telegram HTML, bounded message pages, safe links and complete summaries. |
| `src/job_radar/platform/bot.py` | Private command authorization, per-bot polling/cursors, atomic run/reply intents and web-entrypoint listener lifecycle. |
| `src/job_radar/platform/mail.py` | Operator SMTP configuration, TLS delivery, durable approval emails and safe uncertain-send recovery. |
| `src/job_radar/platform/worker.py` | Exclusive single-worker lock, heartbeat, run processing and interruption handling. |
| `src/job_radar/web/` | FastAPI routes, authenticated server-rendered Jinja templates and local static assets. |
| `src/job_radar/web/auth_routes.py` | Public registration, optional Google callbacks/confirmation/linking and administrator admission UI. |
| `src/job_radar/web/navigation.py` | Validated local login/POST destinations and account-owned inbox context. |
| `src/job_radar/web/static/app.js` | Persistent workspace navigation, validated intent prefetch, history, unsaved forms and live-region refresh. |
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
| `users`, `sessions`, `invitations`, `login_attempts` | Public pending identities, hashed sessions, inert legacy invitations and login throttling. |
| `approval_emails`, `mail_state` | One durable approval notice per account and worker-owned SMTP readiness metadata; no SMTP secrets in SQLite. |
| `user_settings`, `user_secrets` | Account profiles/rubrics/weights and owner/purpose-bound encrypted provider credentials. |
| `user_jobs`, `company_evidence` | Private shortlist states, notes, labels, overrides and sourced employer context. |
| `evaluations` | Account/job semantic cache, assessment result, configuration snapshot and originating run. |
| `app_runs`, `usage_ledger`, `worker_state` | Durable work, progress, atomic cost reservations/usage and worker heartbeat. |
| `deliveries`, `notified_jobs` | Durable Telegram intents, accepted-page checkpoints and per-account notification deduplication. |
| `telegram_bot_state`, `telegram_command_accounts`, `telegram_command_updates` | Per-bot cursors/readiness, account/controller bindings and durable deduplicated command/reply intents. |
| `run_results` | Owner-scoped run snapshots, including cached/pending assessments and digest-only selections. |
| `companies`, `company_aliases` | Public source employer identities, administrator-confirmed websites/aliases and non-inheriting parent links. |
| `company_marks` | Private company labels/notes and local 0–10/unknown rating corrections, keyed by account and company. |
| `company_observations`, `company_products` | Private manual company notes/products; old public automatic records remain archived and excluded from evaluation. |
| `company_source_checks`, `research_excerpts` | Retired research outcomes/private excerpts, retained as historical data; never reused for requests or evidence. |
| `company_job_links`, `company_research_attempts` | Private employer/product associations and retained owner-scoped research history. |

## Account and side-effect invariants

- Share vacancy/source data and source employer identities only. Company notes, products, job associations, settings, assessments, overrides, research history/bills, runs, usage and deliveries remain account-owned. Existing public automatic evidence is read-only history and must never enter new evaluation prompts. Administrators manage accounts and shared identity, never another user's private workspace. Company catalog seeding is independent of private shortlist activity. See [0021](docs/0021-retire-automatic-company-research.md).
- Keep credentials write-only in the dashboard. Store encrypted values with authenticated owner/purpose binding; keep `data/master.key` persistent, 0600 and out of Git/images/logs. Back up the key with the database. Never echo upstream bodies, credential values or exception URLs.
- Development `.env` credentials are imported only by the opt-in tools container/CLI, never normal startup or production. Require private development mode, `.development` DB/key paths, mode 0600, ownership mapping and no active work. Never overwrite/adopt normal users. Preserve blank/unchanged tokens; password/email changes revoke only managed-user sessions. Do not source `.env` as shell code or interpolate secret values. See [development credentials](docs/development-credentials.md).
- OpenRouter is per account, not a shared environment fallback. Keep fixed origins, reviewed explicit model choices, schema validation, safe errors, reservations and no automatic paid retries. Text routing requires supported parameters and price ceilings. There is no AI provider selector or direct-provider credential fallback; use screening modes rules/jev/llm. Migration 003 normalizes current settings/queued work and preserves historical snapshots and retired ciphertext. Evaluator v2 marks earlier assessments stale without starting work. Real API calls require an explicit pilot, not routine tests.
- Every dashboard mutation requires CSRF and an allowed origin. Registration creates inactive pending accounts; all normal signup needs explicit administrator approval, including Google. Ordinary invitations, implicit email admission and legacy toggles are retired; retain historical rows. Follow [0028](docs/0028-open-signup-and-approval-email.md) and never auto-link established accounts by email or reactivate disabled accounts during sign-in. Disable API docs and access logs that could expose invite URLs. Use Secure cookies and configured Host/public-origin values behind public HTTPS.
- Trusted sessions use 30-day idle/90-day absolute limits; shared devices use browser-session cookies, 12-hour idle/one-day absolute limits. Logical devices own hashed tokens, rotating daily with 60-second previous-token grace. Serialize renewal/revocation; never renew previous tokens or resurrect revoked families. Progress/static requests do not renew activity. Password/reset/disable revokes affected tokens/devices; preserve legacy deadlines. Sensitive changes need authentication within 15 minutes, rate-limited password confirmation or a session-bound Google round trip to the already linked subject for Google-only accounts. See [0025](docs/0025-persistent-sessions-and-account-setup.md).
- First administrator setup uses a hashed one-time invitation before any administrator exists; pending registrations cannot block it; write its URL to a new private file, never logs/Git. Only this private operator setup proof can bypass normal approval; Google also requires its explicit bearer token. Approved new accounts sign into profile setup. Never import development passwords/tokens into production implicitly. Migrations 016–017 preserve existing users/settings/history and restrict database/WAL/SHM permissions. Incomplete new profiles cannot start web/bot runs.
- Approval/enabling and unique `approval_emails` intent commit together. Only the single worker receives SMTP credentials; require verified implicit TLS/STARTTLS, never log replies or credentials. Missing config retains queued mail. Bound definite transient retries to three; mark interrupted DATA/sending uncertain and require explicit duplicate acknowledgement before retry. Disabling cancels queued notices. Provider acceptance is not inbox delivery. Migration 018 preserves all historical data and sends no bulk notices. See [email operations](docs/signup-and-email.md).
- Status-only actions preserve notes/labels/overrides; undo checks expected state. Remember inbox context per account and validate returns. Section saves modify only allowed fields; error drafts exclude all credentials/passwords. Dirty-form guards never persist private form data to browser storage. Refresh live regions while preserving scroll/evidence, pause while hidden/dirty and resume on return. See [0026](docs/0026-everyday-workflows.md).
- Saved keys remain unverified until an explicit bounded metadata check; checks never generate text or send messages. Telegram linking uses a hashed one-use ten-minute nonce bound to account/current bot. Accept only fresh genuine private /start messages, reject controller collisions and commit cursor/binding/reply intent atomically. Expired, replayed, inactive or changed-token links never bind. Preserve the single-listener and existing-webhook rules.
- Validate built-in evidence gates: company ratings need legacy account-supplied employer sources or library evidence of the matching field (engineering/career/compensation/prestige). Generic descriptions, size and overall employee ratings cannot establish those dimensions. General library facts cannot confirm vacancy eligibility. Product evidence is company-wide unless privately associated with the role; never inherit parent claims or rate an unnamed client as its recruiter. Compensation needs annual base pay in the target currency; p0 alone cannot confirm eligibility. Unconfigured product interests are dormant in score coverage unless manually overridden. Jev is preliminary: the text stage verifies/corrects findings. Only evidenced unmet requirements meeting reject_threshold skip that paid stage, without forcing rejection.
- Company research is retired. Do not add OpenRouter web tools, scraping, research model/source/budget controls or company research runs. Only `collect`, `evaluate`, `pipeline` and `notify` may be queued. Reject retired provider reservations before spending. Migration 013 strips retired live settings and cancels old queued research without changing completed snapshots, evidence, charges, uncertain reservations or encrypted credentials. Settings accepts the seven exact retired keys only for reading older snapshots; it discards them on serialization and still rejects other unknown fields. The worker cancels late legacy actions without network calls. Historical attempts/diagnostics remain owner-scoped; no new research is started.
- Evaluate vacancies from posting text, source metadata and fresh account-owned manual company evidence. Ignore every public automatic observation/product, even with source context. Preserve private overlay isolation, original numeric units/scales/dates and full bounded source context. Optional built-in company ratings are dormant while unknown; they cannot hold up vacancy match coverage. Manual numeric overrides, including zero, still count. Stale assessments remain in history but are not used for current inbox ranking; show the current rules baseline as pending until explicit processing. Evaluator 3.5/screening 2.5 invalidate old caches without making requests.
- Use one live `salary_min` annual base-pay target; discard the exact legacy `salary_max` profile key when reading old settings, retaining historical JSON. A comparable base range meets the target when its upper bound reaches it or a lone lower bound starts above it. Built-in compensation fit is 10 for meeting, 0 for a known upper bound below target, otherwise unknown. Zero disables the default rating absent a numeric manual correction. Unspecified/total/monthly/foreign/inverted pay stays unknown. Bonus/equity are separate yes/no/unknown `Assessment` facts, never ratings or base-pay additions. Known values need posting `p1+` references, not metadata/company-only evidence. No requires explicit absence; silence stays unknown. Both AI stages extract flags within existing requests; older missing fields stay unknown. Preserve manual corrections and completed snapshots/deliveries. See [0032](docs/0032-single-salary-target-and-benefit-flags.md).
- Company marks are account-owned personal judgments, separate from sourced evidence. Only the four built-in company rating IDs may be set; preserve zero, unknown and blank fallback. Vacancy corrections override company ratings, which override assessment values. Apply this consistently to inbox/tier, sort, queue, snapshots, exports and new digest selection. Marks follow the resolved employer (including private job links/aliases), never parent evidence or another account. Labels/notes/ratings never enter prompts, invalidate caches, create runs or send messages on save. Preserve completed run/delivery snapshots. See [0022](docs/0022-private-company-marks.md).
- Provider responses are bounded to 2 MiB wire and decoded bytes; bound gzip/deflate expansion inside the decoder, never after HTTPX materializes it. Request identity encoding; reject unsupported/truncated encodings, redirects, duplicate JSON keys, non-finite numbers, invalid UTF-8 and nesting deeper than 64. Accept only a complete JSON object or standalone JSON fence. Close streamed responses on every path. Keep timeouts and no automatic paid retries. Diagnostics preserve safe fixed codes, schema paths/types, counts and restricted provider references; never persist raw answers, arbitrary exception strings, prompts, headers or credentials. Old research diagnostic fields are retained for historical display only. Keep known charges and uncertain reservations on failure. See [0019](docs/0019-provider-contracts-and-private-diagnostics.md).
- Persist Jev screening separately in evaluations under screening_key with screening_config. The key excludes text model, summaries, weights and budgets. Keep final history under evaluation_key. Bump both SCREENING_VERSION and EVALUATOR_VERSION for screening prompt/validation changes; final-only changes bump EVALUATOR_VERSION. Never reuse a different tenant’s screening.
- Cache by semantic inputs and evaluator/model/rule versions, not weights. Preserve separate user corrections and retain assessment/configuration history. Weight changes must not make paid calls.
- Application statuses are `new`, `want_to_apply`, `applied`, `ignore`, owned per account. Migration 015 maps saved/dismissed/snoozed to want_to_apply/ignore/new, preserving all other values and historical snapshots. The retired snoozed_until column is inert; do not read it for current behavior or offer snooze controls. Status changes do not submit applications, alter assessments/caches, enqueue work or send messages. Applied is visible in All and its own view; Ignore only in its own view. Historical run lanes/reasons remain readable. See [0023](docs/0023-application-statuses.md).
- Plan evaluation and offline estimates through the same account-owned queue. Prefer valid non-future posting dates, otherwise label first-seen age as approximate; never rejuvenate postings from source creation, last-seen or updates. Default fresh window 14 days, automatic limit 60 days, older/want-to-apply share 20%; borrow idle slots and carry shares across completed automatic evaluations for small/budget-limited runs. Want-to-apply jobs bypass age only; applied, ignored and explicitly source-closed jobs are deferred from automatic evaluation and new digests. Recheck live status before each job. Explicit single-job evaluation bypasses queue deferral. Preserve age-deferred jobs and histories, exclude them from eligible pending counts, and never infer closure or change match scores from age. Queue settings must not invalidate either AI cache. See [0016](docs/0016-recency-aware-evaluation-queue.md) and [0023](docs/0023-application-statuses.md).
- Reserve estimated cost atomically before paid requests; account for thinking output and retain reservations on ambiguous failures. Budgets are application estimates, not provider billing guarantees. Do not automatically replay paid calls or uncertain Telegram sends.
- Distinguish job-local `JobAssessmentError` from systemic `ProviderError`. Continue distinct jobs after invalid assessments, keep failed jobs pending with safe run-snapshot errors and retained Jev screening, and stop after three consecutive failures. Stop immediately on credential/credit/route/rate-limit/network/service errors, including unusable provider envelopes and HTTP-200 error bodies. Preserve valid reported costs even when token counters are unavailable or HTTP status is non-200. Never retry the failed job automatically or discard known charges; retain uncertain reservations. See [0015](docs/0015-isolate-assessment-failures.md).
- Keep automatic exclusion off until evaluated on reviewed cases. Unknown, malformed, timed-out and budget-deferred work stays pending/reviewable. Provider confidence and evidence provenance are not verified accuracy.
- Keep run snapshots independent of evaluation origin IDs and current weights. Scope reads/writes through the run owner. Preserve only validated local run destinations through login. Web command links and worker digests use the same deployment origin; development IDs must never link to production.
- Render escaped Telegram HTML and complete summaries across bounded pages. Checkpoint accepted pages; mark jobs notified only at their final page. Retry the original delivery explicitly without generating another digest. Preserve old plain-text payloads; never replay uncertain sends without acknowledgement. See [Telegram digests](docs/telegram-digests.md).
- Private bot commands are opt-in and authorize current active accounts by bot token + positive private controller ID. Fail closed on ambiguous routing. Never enable polling for the same bot in multiple deployments. Persist offset, command, run and reply intent atomically; enforce active-run and cooldown guards. Ignore stale/forwarded/group/edited commands. Recheck binding before replies, never replay uncertain replies, preserve existing webhooks. The listener owns a separate connection and exclusive `.telegram.lock` under `job-radar serve`; join it completely before releasing that lock. Stop web before checking active work during deployment, then stop worker: this drains command acceptance before the guard check. Workers do not poll. See [commands](docs/telegram-commands.md).
- Own one durable worker per database. On restart, interrupt active runs rather than replaying them. Keep delivery intent/status durable; acknowledge possible duplicates before uncertain retries.

- Optional Google identity uses only operator `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` on web, a fixed origin and `openid email` scopes. Keep ID/access/refresh tokens out of storage/logs; encrypt transient PKCE verifiers and hash browser/state/nonce proof. Preserve CSRF, no redirects, total time/size bounds, RS256 issuer/audience/nonce validation, email authority checks and stable subject identity. Public signup cannot grant admin, activate by matching an email or legacy invitation, or access private routes; status transitions and admission are transactional. Existing password users connect Google explicitly after recent auth. Runtime `.env` is Compose interpolation only; do not pass development `TEST_*` credentials to normal services. See [Google operations](docs/google-sign-in.md).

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

Keep verification proportional to the change. Run focused tests locally and rely on required PR CI for the full offline suite, packaging and Compose checks. Run the full suite locally when broad changes, failures or unavailable CI justify it. Browser checks cover affected user flows. Reuse successful results while their code, dependencies and relevant configuration are unchanged; after a fix, review the delta and rerun affected checks. Documentation-only changes need content/link checks, without local application builds, browser runs or development container deployments. Do not repeat passed checks without a new change, failure or unresolved concern.

A real ingestion changes local observations and consumes public API requests; use it when validating ingestion behavior, not as a documentation check. Never overwrite a backup destination. Migration and restore procedures are in [docs/operations.md](docs/operations.md).

## Branches, review and deployment

UI follows [visuals/design-guide.md](visuals/design-guide.md): dark monochrome surfaces, local console fonts, white primary actions, and green/yellow/red only for meaningful states. Color must supplement explicit labels/numbers and must not change ranking semantics. Unknowns remain gray and unscored. Use the shared rem typography scale: 16px body/controls, 14px minimum meaningful metadata, 17px descriptions at the default root; honor browser font preferences and check narrow layouts/200% resizing. Lighthouse scores supplement rendered-size and visual checks; its font-size audit was removed in version 13. See [0029](docs/0029-readable-typography-and-lightweight-checks.md). Keep font licenses, mobile account/logout access, focus/skip navigation, responsive forms and independently scrolling tables. Do not introduce CDNs or a frontend build pipeline for presentation changes.

Preload both bundled font weights, use optional display and cache only successful GET/HEAD responses for the explicit content-hashed font paths. When font bytes change, update filenames, CSS, base preloads and the cache allowlist together. Never extend public caching to private HTML, account/export responses, errors or cookie-setting responses. Check actual rendered glyphs before font readiness on cold/warm navigation and delayed/failed downloads; waiting for `document.fonts.ready` alone misses flashes. See [0030](docs/0030-stable-font-loading.md).

Workspace GET navigation updates the main region, breadcrumb/title and sidebar selection in place; retain ordinary links and native mutation forms as fallbacks. Only enhance known same-origin HTML workspace paths. Intent prefetch holds at most one unused HTML response in memory for five seconds, never browser storage or HTTP cache; it must not renew activity or remember filters. Before showing a prefetch, POST current CSRF and a validated destination to `/navigation/context`; recheck owner/UI revision, renew activity and remember an actual inbox selection there. Account/session changes and asset revision mismatches require a document load. Preserve unsaved edits, history/scroll/focus/mobile controls and current-view-only polling; abort superseded navigation/stale refreshes. See [0031](docs/0031-progressive-workspace-navigation.md).

- Work on `codex/*` development branches and merge through pull requests into `main`. Never develop in `/opt/job-radar/current`; it points to an immutable release snapshot.
- Use `sudo ./scripts/develop.sh` for a branch container stack. Do not copy production data, encryption keys or account credentials into development. Choose `JOB_RADAR_DEV_PORT` for simultaneous stacks.
- Before merging, the current **subscription-authenticated Codex** agent performs a focused review of the PR diff and directly affected behavior/interfaces. Check fault tolerance, security, tenant boundaries, persistence/migrations and deployment where the change affects them; follow dependencies as needed. Use the existing ChatGPT login; never provision an AI API key or API-billed review action. Routine changes do not start a separate reviewer process. Full codebase audits and separate reviewer runs happen only when the user requests them. See [0024](docs/0024-focused-reviews-and-proportional-verification.md).
- Resolve blocking findings and attest to the final exact head. After a follow-up commit, review its delta and affected interactions, reusing prior review/test evidence for unchanged inputs. Record a fresh report/status for the final head; identify scope, relevant base/prior reviewed SHAs, reused evidence and new validation. Never carry a passing status to an unreviewed head or describe a focused self-review as an independent/full audit. Use personal-infra's `scripts/record-codex-review.py`; it publishes GitHub metadata only.
- PR checks and the `codex-review` status must pass on the exact PR head. Production validates every new first-parent main commit against its merged PR, head review and latest successful PR check workflow before building anything. GitHub's current private-repository plan does not support branch protection: production rejects bypasses, but GitHub's merge button is not protected. The repository owner and existing GitHub credential are trusted administrators.
- Production deployment is triggered by a push to `main`. The VM uses a root-owned guard from personal-infra, not PR code on a self-hosted runner. Only web joins `proxy`; worker stays on its private project network. Trust forwarded headers only from configured proxy CIDRs; no wildcard trust.
- Keep the database and master key in the original ignored `data/`; releases mount that directory. The deployer refuses to interrupt queued/active runs, backs up DB+key before replacement and waits for both services. It does not restore data automatically after a failed migration. See [deployment](docs/deployment.md).

## Documentation conventions

- Keep `README.md` brief and user-facing. Put extended instructions in `docs/usage.md` and `docs/operations.md`.
- Keep this file focused on structure, interfaces, invariants and maintenance workflow. Update the map when responsibilities move.
- Record significant design decisions as `docs/NNNN-short-kebab-case-name.md` using the next unused four-digit number. Include status, date, context, decision and consequences. Describe implemented decisions honestly; label proposals as proposed.
- Keep [docs/index.md](docs/index.md) current. Supersede a changed decision with a linked new record; retain the old record as history.
- Keep experiment counts and evidence in `reports/`, linked from docs. Do not hardcode changing counts in the README or present calibration results as independent validation or market recall.
