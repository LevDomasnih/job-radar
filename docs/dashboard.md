# Dashboard and personal evaluation

## Start and sign in

The application has a FastAPI/Jinja dashboard and a separate durable worker. Both use the same SQLite database and persistent encryption key. Compose publishes only `127.0.0.1:8805`; it does not expose an internet service.

```bash
mkdir -p data
docker compose up --build -d
docker compose exec web job-radar create-user you@example.com --admin
```

The account command prompts for a password twice without echoing it. There is no default account or password. Open `http://localhost:8805` on the server, or forward its loopback port over your existing SSH connection. Set `JOB_RADAR_UID` and `JOB_RADAR_GID` to the owner of `data/` if different from the VM's default 1002. On this VM Docker commands require `sudo`.

For local development with Python 3.12+ and uv, use two terminals:

```bash
uv sync --frozen
uv run job-radar create-user you@example.com --admin
uv run job-radar serve
```

```bash
uv run job-radar worker
```

`--db`, `--master-key-file` and `--search-config` are global options, before the subcommand. Both processes must use the same database and key. `worker --once` processes at most one queued run; `worker --check` checks its heartbeat.

## Configure your workspace

**Job search** keeps Overview, Inbox, Want to Apply and Tracking visible. Inbox offers Selected for you by AI, Needs human review, Processed, Ignored and All positions. Processed includes positions with your AI or personal activity, showing current application state alongside AI results; untouched collection stays in All positions. Want to Apply is one view of your explicit selections, with no submenu. After submitting an application yourself, mark Applied and use Tracking for Applied, In progress, Rejected, Ghosted, Offer and Insights. Other closed outcomes remain under All closed.

**Search customization** holds preferences, criteria and discovery searches; **Execution** holds Runs and Connections & budget; **Notes** holds Company notes and Position notes; **Settings** holds Account, Export, Sign out and admin-only Administration. Use **More** on phones for these secondary groups. Expanded groups and More stay open across page navigation, reload and saves in the same browser tab. Selecting a new section opens its group without closing others. Signing out clears this preference.

Use [Search setup, Overview and complete history](personal-workspace.md) for a personal collection plan and daily navigation. New signups start with no assigned queries and must explicitly choose presets, use a generated draft, or save a manual plan before collecting positions.

**Search setup** shows your current plan, with separate **Starter presets · Quick start**, **From your profile · Tailored for you**, and **Advanced** subpages. Presets, generated drafts and manual queries require review and explicit **Use this search**. Required profile checklist entries stay visible; optional context is collapsed. Manual queries, private presets and generated JSON/API requests remain in Advanced. Generation uses GPT-6.2 Sol at medium reasoning with your OpenRouter key and budget, independently of the vacancy-review model. Generation and review do not change the active search or start collection. See [0074](0074-focused-search-setup-subpages.md) and [0072](0072-sol-search-generation.md).

After administrator approval, sign in to **Overview**. Its yellow configuration checklist links to your CV, target role, search, evaluation settings, connections, budget and pipeline execution. It disappears when required saved inputs are ready; valid defaults, an explicit manual-only or automatic execution choice, and disabled optional delivery channels count as configured. **How it works**, between Notes and Settings, explains collection, evaluation and the pipeline and stays available at `/how-it-works`. Choose **Keep me signed in** on a trusted device for a 30-day inactivity limit and 90-day maximum. Leave it unchecked on shared computers. **Account → Signed-in devices** lists and revokes sessions. Sensitive changes ask for password or connected-Google confirmation after 15 minutes; ordinary use stays signed in.

**AI connection:** save your OpenRouter key under Connections & budget. It covers Jev screening and the selected text model; Luna, DeepSeek and Qwen choices are available. The [ten-case verifier comparison](../reports/cheap-model-comparison-2026-11-09.md) found DeepSeek cheaper with evidence-quality tradeoffs; Qwen hit rate limits in that experiment. Luna remains the default. GLM is shown as unavailable after failing the live request-compatibility pilot; saved model configurations are retained. Model changes mark assessments stale; credentials remain per account. See [model and development setup](development-credentials.md).

**Search customization:** use **Your profile** for CV, additional experience/skills, target roles, additional education and filtering notes; **Location preferences** for current residence, accepted destination countries/cities with per-destination Remote/Hybrid/Office choices and optional excluded remote work countries; **Search preferences** for employment types, Languages I can work in, posting age/freshness and search notes; **Compensation** for annual base-pay target/currency and equity preference; and **Product preferences** for interests and anti-interests. Supported anti-interest overlaps go to human review; they do not automatically exclude positions or lower Match. **Ranking weights** is a separate page after these preferences. Each page saves independently. Saving Location preferences applies collection and review locations from the next run without regenerating role queries; queued runs retain their snapshot. Excluded remote countries guide review of explicit work-country restrictions; country tags and employer headquarters do not establish restrictions. Filtering notes in Your profile guide job evaluation; search notes guide query generation only. Product interest stays unknown until interests are supplied; its weight is dormant for match/coverage until then, unless you enter a manual rating. Weights are relative; zero removes a rating's contribution to match. A weight change recalculates ranking without an AI request. Profile, product-interest or rubric changes mark previous assessments stale.

Default ratings compare advertised technical fit, disclosed comparable base pay and supported product interest. Automatic company tier and career-growth predictions are retired. Company opinions remain optional private application notes and never affect ranking.

**Evaluation criteria:** defaults and custom criteria are private to your account. Enable/disable defaults or customize your own copy; add, edit, disable or remove your custom criteria. Missing defaults appear disabled until you enable them. Requirements check must-haves (met/unmet/unknown), ratings contribute weighted 0–10 values to Match, and labels select a category without changing Match. The form explains the selected type; ratings have concrete low/middle/high evidence and labels have a finite option list. Enabled criteria guide AI screening, assessments and notification qualification; Searches independently controls collection. Changes apply to new runs, with queued/running snapshots and past results preserved. Identifiers are generated internally and retained on rename. See [0047](0047-private-default-and-custom-criteria.md).

**Pipeline execution:** explicitly choose **Manual only** or **Automatic** under Schedule. The suggested option is Automatic every 1 day; visiting the page enables nothing. Automatic starts its first run once all required saved setup is ready, then repeats every 1–8760 hours or 1–365 days within your saved limits. Manual runs remain available from Overview when setup is ready. Existing enabled schedules keep their cadence; previously disabled/unset schedules ask for an explicit choice. See [execution choice](0083-explicit-execution-choice-and-setup-ready-start.md).

**Connections & budget:** use the Connections, AI & spending, Schedule, Job queue, Notifications and Telegram tabs; each section saves independently. AI & spending leads with spending/job limits and a plain-language review summary. Model selection, screening strategy, AI review and automatic exclusion are under Advanced settings, closed by default; opening or closing it changes no saved settings. Keys start as **Saved · not verified**. Explicit checks read provider metadata without generating AI text or sending messages. Key acceptance does not guarantee available credits or model access. Invalid settings stay in the form with safe errors, and navigation guards unsaved edits. Blank credential inputs preserve an existing value. Remove explicitly deletes that account's saved credential. Saved values are not returned to the browser, including masked suffixes.

| Mode | Credentials | Behavior |
| --- | --- | --- |
| Rules, summaries off | None | Deterministic work-mode detection and comparable annual base-pay check; other criteria stay unknown. |
| Rules, summaries on | OpenRouter | Rules supply the baseline; the selected text model produces evidence-based dimensions and a brief. |
| Jev (new-setup default) | OpenRouter | Jev supplies preliminary findings and source references. With text verification enabled, the text model checks all dimensions against the source, corrects screening mistakes, and writes the brief. Confirmed requirement failures can skip that paid step while remaining reviewable. |
| Text model | OpenRouter | One structured assessment containing dimensions, brief, concerns and questions. |

New accounts default to Jev 1.14 screening followed by GPT-6 Luna verification and summaries, with automatic exclusion off. Saved account choices are preserved. Both stages receive the same frozen CV/profile/posting context; text output is constrained by enabled criteria and current passage references. See the [context and contract audit](../reports/jev-luna-default-audit-2026-11-19.md). Jev screening has its own cache and history entry, so changing the text model reuses unchanged screening. Both call fixed OpenRouter endpoints with a single account-owned key in the Authorization header. There are no user-configurable upstream URLs or model-controlled tools. Existing assessments and completed configuration history remain available; stale results require explicit authorized reevaluation.

The default per-run allowance is USD 0.50, monthly allowance USD 5, and 30 new/changed jobs evaluated per run. These are editable starting values, not a paid subscription. Application accounting uses estimated provider rates, conservative reservations before calls, and token usage afterward. It is not a provider-enforced billing cap. Interrupted or ambiguous calls retain their reservation. No paid request is retried automatically. A malformed individual assessment stays pending with an error on its run-results card while other jobs continue. Three consecutive assessment failures stop the batch. Credential, credit, route, rate-limit, network and service failures stop immediately; completed assessments and charges are retained. Remaining work stays pending when limits are reached. Current prices and vendor billing remain authoritative.

Company reputation and workplace promises are not automatic scores. Salary target fit requires disclosed annual base pay in the target currency. Discovery metadata alone cannot confirm hiring eligibility. Unknown ratings are excluded from Match, without a coverage threshold. The known weights are renormalized; no known ratings means no score. Defaults are Technical fit 4, Salary target fit 2 and Product interest 1. Unresolved must-have checks still require human review. Language requirements are separate from Location fit; Education requirements are optional and disabled by default. For these stock checks, a posting with no mandatory requirement can be Not applicable.

Automatic exclusion is **off by default** while quality is being reviewed. A requirement failure remains a review flag. If enabled, exclusion needs an evidenced unmet requirement at or above the configured confidence threshold; a high preference score cannot undo it.

## Work through opportunities

- After marking Applied, use [Tracking](applications.md) for a dedicated application workspace with shared position/company notes, linked saved evaluation, progress, next action, activity and funnel insights. Updates make no AI requests and send no messages.
- For applications submitted elsewhere, use **Tracking → Add application** or your linked private bot's **`/track`** command. Enter the position, company and optional link; they share the same Tracking stages and Insights.
- The inbox searches company/title/your notes, filters personal or AI labels, segment and discovery date, and sorts by match or individual ratings. Working arrangements remain labels. AI approval does not add jobs to Want to Apply; your selection is required. All positions retains jobs regardless of personal state.
- Job details show the brief, component ratings, model confidence, source passages, original stored description and application link. Passage references establish provenance, not semantic correctness or employer verification.
- Set each vacancy to New, Want to apply, Applied or Ignore using actions on its card or near its title. Undo will not overwrite a later edit. Inbox filters are remembered per account. Want to Apply and Tracking retain their own list/filter return links through vacancy inspection and notes/progress saves. Applied positions stay visible in All positions; Ignored has its own Inbox tab. Add private labels, notes and corrections. A blank correction uses the model; `unknown` can clear an unsupported numerical rating. Your feedback survives reevaluation. Status edits are private, make no AI calls and do not submit applications. Existing Saved/Dismissed entries migrate to Want to apply/Ignore; Snoozed entries become New.
- Add plain Company notes or Position notes from any position, at any stage. Notes lists only companies/positions with your saved entries. Company notes support separate add/edit/delete entries, without required sources or ratings; new notes never enter AI prompts.
- Assessment history opens a readable saved assessment with its original JSON available under Technical export. **Settings → Export** has separate JSON downloads for jobs with current assessments and complete application history, all company/position notes, and complete pipeline execution history with reported costs and unconfirmed reservations. The old `/export` combined download remains available for saved links.

Vacancies themselves are shared source data. Profiles, criteria, assessments, spending, run history, delivery state, application statuses, tracking, notes and credentials are account-owned. Administrators approve or disable accounts, but the dashboard does not grant administrators a view of another user's private workspace. Operators with database and encryption-key access can decrypt credentials; this is encryption at rest, not end-to-end encryption.

## Run the pipeline

Use the inbox's **Run job radar** button, or individual controls in **Runs & delivery**:

1. Collect public source vacancies using your initialized personal search plan, compiled with your saved Location preferences and working/posting languages.
2. Reuse unchanged complete assessments; evaluate eligible pending Inbox jobs up to the job and spending limits, preferring the newest postings while reserving capacity for older unreviewed Inbox roles.
3. Persist progress and partial results. A confirmed text-output failure can receive one budgeted recovery after other postings, reusing its preliminary screening. Recovery allows at most three extra calls/run within the lesser of $0.05 and 20% of the per-run budget, also respecting run/monthly limits. Unconfirmed charges and refusals require review. Invalid individual assessments do not block other jobs; account/service failures and three consecutive assessment failures stop the batch. Failures do not reject vacancies.
   Overview and Runs show the assessment backlog independently of run completion. Completed runs with unresolved individual failures show **Completed with assessment issues**; early stops show **Stopped early**. Pending positions show their recovery status and next eligible time. Confirmed output failures cool down for one hour before later runs (24 hours for other known-charge failures); after three automatic attempts, review the position and explicitly confirm any further charge.
4. Optionally send email and/or Telegram digests of new or updated eligible results.

Starting a web run opens its progress/results directly. If a run is already active, the app opens that run. Progress updates preserve scroll and expanded evidence, and resume when you return to the tab. One queued/running run per user is allowed. A single worker serializes runs across accounts. Runs snapshot preferences; later changes make the result stale when appropriate. A reduced spending limit is respected even by an already queued run. Cancelling stops between evaluation jobs; an in-flight upstream request may complete. Collection completes its current bounded batch before evaluation cancellation takes effect.

Manual run controls, dashboard, run-triggered digests and optional private bot commands are implemented. Opt-in [pipeline scheduling](scheduling.md) runs every 1–8760 hours or 1–365 days. Application submission and CV tailoring remain outside scope.

### Queue priorities

Under **Search customization → Search preferences**, set the posting age limit and fresh window; defaults are 60 and 14 days respectively. The fresh window must fit within the age limit. **Connections & budget → Job queue** controls the evaluation share for older, unreviewed Inbox jobs, initially 20%. Fresh slots process newest postings first; older slots use promising existing findings, with priority falling as postings age. Empty lanes lend their capacity, and the older share carries across small runs. This changes processing order, never your match rating, and makes no extra AI calls.

Older jobs stay in your inbox with a deferral explanation. **Want to Apply**, **Ignored** and all current **Tracking** records end AI review, including closed application outcomes. They have no evaluation/retry action and stay out of routine review and new match digests. Profile or posting changes do not restart their review. Notes, existing assessments and application actions remain available; a request already in flight may finish and retain its reported charge. Other Inbox jobs retain **Evaluate this job** for a direct assessment within your normal budgets. The age limit also controls the collection window. Use 30 days for a tighter search or 90 for a wider one. When posting date is missing, the interface labels age as time since first discovery. Age alone never marks a job closed. See [0088](0088-all-personal-decisions-stop-review.md).

Runs & delivery separates eligible pending jobs from deferred jobs and estimates the same selection that the worker will use before collection changes the pool. Run results preserve each vacancy's original age and deferral reason. See [the queue decision](0016-recency-aware-evaluation-queue.md) for the exact policy and limitations.

## Company and position notes

Use [Notes](company-library.md) for plain company entries and position-specific notes. Company pages show your positions as individual horizontal cards. Relationship, product and metric forms are removed; existing private content is preserved as ordinary notes. All notes stay private and new notes do not affect scoring, AI inputs, queue priority or notifications.

## Telegram and accounts

Create a bot through BotFather, then save its token in Connections. Under Telegram choose **Link my Telegram chat**, open the one-time link and press Start. The bot links your private chat automatically and confirms with dashboard links. The link works once, expires in ten minutes and enables private commands. Automatic digest choices remain unchanged. Manual and group IDs remain under Advanced. Under Notifications, enable delivery and choose the match threshold, maximum items and review inclusion. Telegram reports quiet runs; email requires new results. Each account owns its destination and token. Bot tokens/chat IDs must belong to the destination the user intends. Enable [private commands](telegram-commands.md) to use `/run`, `/track`, `/cancel`, `/links`, `/history` and `/help`. A positive personal chat ID also authorizes commands; group digests need a separate positive private controller ID. Enable polling in one deployment per bot.

Unchanged already-announced jobs are suppressed. Changed vacancy content or a match increase of at least one point can trigger a new alert. Want to Apply, Ignored and currently tracked jobs are skipped. Pending/stale assessments are skipped. Unknown eligibility is included only when review notifications are enabled and is visibly marked.

Failures and uncertain delivery outcomes appear in Runs & delivery. Retrying an uncertain result requires acknowledging a possible duplicate. Retrying delivery does not rerun AI. Delivery is not guaranteed exactly once across network failures.

Password login is the default. Anyone can sign up: email verification → password setup → administrator approval. Google skips the email step only with authoritative ownership proof. Optional Google sign-in appears only when configured. **Administration** separates unfinished verification from ready-to-review registrations, blocks unverified approval/re-enabling, and shows verification/approval email status and recovery controls. There are no user invitations. Admins see email-verification metadata without other users’ private workspaces. See [signup and email](signup-and-email.md) and [Google setup](google-sign-in.md).

Existing users connect Google under Account, preserving the same workspace. Google-only users confirm sensitive changes with their connected identity and can add a password before disconnecting Google. Password changes revoke sessions. Server recovery through `job-radar reset-password email@example.com` enables password login, prompts securely and revokes sessions. Disabling an account revokes sessions and cancels queued work.

## Public HTTPS access

To put this service behind an authenticated public HTTPS deployment, configure a chosen hostname and a TLS reverse proxy, preserve its Host header, and set `JOB_RADAR_PUBLIC_ORIGIN=https://chosen-hostname`, `JOB_RADAR_ALLOWED_HOSTS=chosen-hostname` and `JOB_RADAR_SECURE_COOKIES=true`. Keep application ports bound to loopback. Use the configured origin for browser-form checks and sign-in links. Production is available at https://jobs.valeriizhyla.com through authenticated HTTPS with Secure cookies. The default/local Compose setup remains private; Tailscale, SSH and firewall configuration is unchanged.

Telegram digests use formatted, complete summaries and link to authenticated [run results](telegram-digests.md). The same run snapshots are available from Results in run history; changing weights or later evaluations does not change them. Large digests can span messages; delivery retries resume after the last accepted page.

### Salary target and benefit flags

Set one **Minimum base salary target**, expressed as annual base pay in your selected currency. A €120k target fits €100k–140k and €140k–170k. The range's lower end does not need to reach your target. An established upper bound below target contributes 0 to compensation fit; a qualifying range contributes 10. This remains a weighted preference. Use 0 to disable it. Missing/incomparable pay stays unknown; bonus/equity are never added to base salary.

New AI assessments include separate **Bonuses** and **Equity** flags with Yes / No / Unknown. Unknown includes not yet assessed, not stated and ambiguous. No requires explicit absence; conditional eligibility is explained alongside the posting evidence. These flags do not affect match scores. Find them on vacancy/run cards, in detail/history evidence, exports and new Telegram digests. Old results remain unchanged; reevaluate explicitly to populate the new fields. No extra provider request or automatic paid processing is introduced.

Ranking compares advertised technical fit, comparable base pay and configured product interest. Company metrics and career-growth predictions are retired. Postings are unverified claims: summaries attribute advertised responsibilities; learning, promotion, team and culture promises belong in interview questions. See [0035](0035-posting-fit-without-company-or-growth-scores.md).

## Your profile

Your profile uses a private CV as current experience, with separate **Target role**, **Additional experience**, **Additional skills**, **Additional education** and **Filtering notes** tabs. See [CV and profile](cv-and-profile.md). Optional **Additional education** is a free-form text field supplying context without ranking university prestige; the disabled-by-default **Education requirements** criterion can be enabled under Evaluation criteria. **Location notes** live on Location preferences. No years of experience or career-level selection is needed. Describe the responsibilities you want, alternatives and exclusions in your own words. Your profile guides matching; **Search setup** controls collection and remains separately editable. See [the profile decision](0057-simple-cv-profile-and-navigation.md).

## Notification channels

In **Connections & budget → Notifications**, choose email, Telegram, both or neither. Email uses the verified sign-in address and the operator’s configured mail service; no user mail token is needed. Common match/item/review filters apply to vacancy digests in both channels, with independent deduplication and delivery history. Failure alerts bypass match filters: Telegram reports each failed run, and email sends at most one failure alert per rolling seven days. Results remain on the website. See [notifications](notifications.md) for setup, recovery and the email preview.

Administrators can open **Administration → Operations** for per-user pipeline counts, outcomes, AI costs/reservations, tokens and schedule/current-run state, with pause/cancel controls. Private job results and credentials remain account-owned. See [administrator operations](admin-operations.md).

**Equity expected:** under Compensation, enable a separate equity-availability rating in Match. Cited Yes scores 10, explicit No scores 0, and unknown equity stays missing evidence. Adjust its relative importance under Ranking weights. This recalculates locally from stored equity evidence and keeps annual base pay separate.

**One search setup:** `/searches` holds the account’s one active collection setup, containing one or more queries. Private presets are alternatives; applying one replaces the active setup. Only one pipeline run may be queued/running per account. Search setup → Advanced contains **Postings fetched per query per run** (default 10). Each query and location/work-arrangement variant gets that limit, including previously seen postings. **Save collection limit** changes only that limit; it does not activate queries or start a run. AI review has its own limit under AI & spending.

Select several **Languages I can work in** in Search preferences. Saving applies those posting languages to all queries from your next run; AI review also checks the selection and explicit language skills in your CV. No proficiency field is required. Unconfirmed mandatory language requirements need human review. None selected leaves posting language unfiltered; source tags can be incomplete.

Selecting a destination means you are willing to work there, including moving for hybrid/office roles. Location preferences no longer asks about relocation or visa sponsorship; default AI review leaves employer immigration/work-authorization checks outside matching. Existing users save Location preferences once to retire earlier constraints. Queued runs retain their previous snapshot.

Evaluation criteria cards show each rule’s purpose and effect. Use the top-right switch to turn a criterion on or off in place; **Edit** changes its instructions without changing that switch. Must-have checks affect selection, Match ratings contribute scores, and position labels describe jobs without changing Match.
