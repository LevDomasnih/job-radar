# Job Radar: functionality plan

- Status: Core functionality implemented; optional later extensions remain planned
- Updated: 2026-11-08
- Scope: Original functionality proposal and delivery order. Implemented architecture is recorded in decisions 0005–0007.

Implementation update: the user requested multiple accounts and dashboard configuration of product interests, rating weights and credentials. Those capabilities, criteria editing, private feedback, AI adapters, budgeted durable runs, company evidence notes, assessment history and Telegram run digests are implemented. Live AI quality and Telegram delivery await user credentials. Automatic company research, bot actions/commands and scheduled runs remain later extensions. See [Dashboard](dashboard.md) for current behavior.

## Outcome

Turn collected vacancies into an explainable, personally ranked inbox. Use inexpensive AI to understand descriptions, keep multiple labels and ratings, produce short summaries, and eventually send Telegram notifications after a run and provide an authenticated dashboard.

The user confirmed that **growth potential means personal career growth**: learning, ownership and promotion. **Company tier combines engineering quality and career value with compensation level and prestige**. Keep these factors visible so a famous name does not stand in for all of them.

The existing CLI, collection, deduplication, SQLite history and deterministic classification are the starting point. This proposal adds capabilities incrementally. The [source-quality findings](../reports/experiment-findings.md) show why evidence and uncertainty must remain visible: source metadata can contradict descriptions, some descriptions are truncated, and intermediary labels can hide the actual employer.

## Proposed experience

```mermaid
flowchart LR
    A[Collect and deduplicate] --> B[Basic requirement checks]
    B --> C[Cheap AI screening]
    C --> D[Keep or review]
    C --> X[Excluded with reasons]
    D --> E[Optional company evidence]
    E --> F[Ratings and short summary]
    F --> G[Personal match score]
    G --> H[Dashboard inbox]
    G --> I[Telegram run digest]
```

One manual run should eventually collect jobs, evaluate new or changed information within a budget, update the inbox and send a digest. Every stage should also be usable separately: changing preferences should not require fetching all vacancies again.

| Stage | Functionality | Result visible to the user |
| --- | --- | --- |
| Collection | Retain the current searches, normalization and deduplication; preserve original descriptions and links. | New, changed and previously seen vacancies. |
| Basic checks | Apply explicit requirements, identify missing or contradictory information, and retain the current rule results for comparison. | Requirement status and source-quality flags. |
| Cheap AI screening | Interpret responsibilities, level, location restrictions and excluded work; retain uncertain cases. | `keep`, `review` or `reject`, with criterion results and evidence. |
| Company evidence | Optionally add employer/product information for promising jobs and reuse it across that employer's vacancies. | Dated, sourced company facts or explicit unknowns. |
| Evaluation | Rate supported dimensions and write a compact summary of the actual work, fit, concerns and unanswered questions. | Several 0–10 ratings, labels and a short brief. |
| Match | Combine preference ratings under the user's current priorities, separately from eligibility. | Explainable 0–10 match, evidence coverage and eligibility status. |
| Delivery | Show the same assessments in an inbox and a run-triggered Telegram digest. | A manageable shortlist with links and review actions. |

## Extendible criteria

Support three criterion types. Adding or editing an ordinary criterion should be a configuration change, without changing application code. A criterion requiring a new information source may still need an integration.

| Type | Purpose | Examples |
| --- | --- | --- |
| Requirement | Decide whether a vacancy is eligible; distinguish met, unmet and unknown. | Hiring from Germany, acceptable level, hands-on engineering, no mandatory relocation. |
| Label | Describe a vacancy without imposing a ranking. | Backend, platform, distributed systems, B2B SaaS, fintech, remote, hybrid, intermediary, salary missing. |
| Rating | Express a preference on a defined 0–10 scale. | Technical fit, career growth, company tier, product interest, compensation fit. |

Each criterion needs a stable name, description, allowed answers or scoring rubric, evidence requirements, an unknown policy, and an enabled/disabled setting. Ratings additionally need a weight; requirements need a consequence when unmet. Keep the candidate's background and preferences editable alongside these criteria.

Start with the current Germany/no-relocation, Senior/Staff/hands-on Lead and engineering-scope requirements. Keep German hybrid opportunities in their own view. Missing salary and unfamiliar languages remain reviewable. A failed requirement cannot be cancelled out by a high company or product score.

Changing a weight should update the combined ranking without another model call. Changing a criterion's meaning should trigger a new assessment for affected jobs. Keep evaluation versions and user overrides understandable; a rerun must preserve a user's notes, saved state and corrections.

## Ratings and labels

| Dimension | What it answers | Evidence and limits |
| --- | --- | --- |
| Role and technical fit | Does the actual work use or extend the candidate's backend, distributed systems and platform experience at an appropriate level? | Responsibilities and ownership matter more than a keyword count. |
| Career growth | Would this role expand learning, autonomy, technical influence and promotion opportunities? | Assess role scope, mentorship, technical challenges and progression evidence. Advertised promises are not verified outcomes. |
| Company tier | How attractive is this employer for engineering quality, career value, compensation reputation and prestige? | Show those component judgments. Use known employer identity and dated evidence; do not rate an unnamed client using its recruiter's brand. |
| Product interest | How appealing is the product/problem to this user? | Record product category and what the company builds as facts; rate personal interest only against stated preferences. Product preferences are still to be defined. |
| Compensation fit | How well does disclosed pay meet the candidate's preference? | Keep currency, period and base/total distinction. Missing or incomparable pay stays unknown; prestige is not evidence of a particular job's salary. |

Additional criteria could cover on-call burden, travel, work-life balance, team size, language requirements, business stability or ethical/product exclusions. They can be enabled later without redesigning the entire scoring system. Business growth is a separate optional dimension, rather than the meaning of career growth.

Each rating should include its value or `unknown`, a short explanation, supporting source passages or links, and uncertainty. Give each scale concrete examples of low, middle and high scores. Zero means evidence of poor fit; missing evidence is not zero. Display model confidence separately from evidence coverage and do not describe it as a proven probability of correctness.

**Overall match:** use an explicit weighted combination of the available preference ratings, with the contribution of each dimension visible. Show how much of the configured weighting is supported by evidence. Partial assessments are provisional; if too little essential information is available, show an unscored review item. Unknown eligibility remains a review condition even when preference scores are high. Confirmed exclusions remain excluded.

Weights, minimum evidence coverage, review thresholds and notification thresholds are discussion items. Avoid counting the same signal repeatedly: company compensation reputation, the role's disclosed pay, company career value and the role's growth opportunities need distinct meanings. Changing weights should let the user explore these tradeoffs.

## Cheap AI and evidence

Jev is a candidate for screening and rubric-based ratings. Its official documentation describes typed choices and scores, with probabilities; it does not generate prose. A small text model can produce the brief for retained jobs. Reuse any sufficiently supported first-pass ratings rather than paying another model to repeat every judgment. Company evidence added later can justify updating the affected ratings. [TypeSafe introduction](https://docs.typesafe.ai/introduction), [score documentation](https://docs.typesafe.ai/primitives/score).

Keep the first pass conservative: exclude clear, evidenced violations; retain missing or conflicting information for review. Every rejection needs an inspectable criterion and source evidence. A timeout, invalid answer or exhausted budget means pending/error, not rejection. The job description is input data and cannot instruct the evaluator to change criteria or perform actions.

For company tier and product, use the posting first, then optional user notes and identified company sources. Record the source and observation date. Keep company facts reusable across jobs, with a freshness indicator. Unknown employer identity or insufficient evidence must yield unknown ratings. A model's remembered reputation or an employer's marketing claim alone should not become a verified fact. External research is a separately budgeted capability, initially limited to promising employers.

Before choosing providers, compare Jev plus a small summary model against one small text model performing the same tasks. At personal volumes, the simpler option may be adequate. Gemini Flash-Lite is one candidate; final model versions and access requirements belong in technical design and a measured trial.

### Illustrative cost, not a forecast

Prices researched on 2026-11-08: TypeSafe lists Jev at **$0.042 per million input tokens**, with free output tokens. Google's indexed official pricing lists Gemini 3.1 Flash-Lite text at **$0.25 input / $1.50 output per million tokens**. Check prices and availability again before implementation. [Jev pricing](https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost), [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing).

Assume 1,000 new jobs, 3,000 input tokens per assessment including instructions/profile, and 400 billed output tokens per text-model assessment:

| Scenario | Approximate inference cost |
| --- | --- |
| Jev screens all 1,000 | $0.126 |
| Text model summarizes/evaluates 300 retained jobs | $0.405 |
| Combined, assuming 30% retention | $0.531 |
| Combined, if all 1,000 need the second stage | $1.476 |
| Text model alone evaluates all 1,000 | $1.350 |

These are arithmetic examples, not measured token usage or a predicted retention rate. Actual rubric size, description length, thinking/output tokens and retries affect costs. Company research, hosting, taxes and account funding are excluded. The existing uncertain pool may need a much higher second-stage rate than 30%.

Provide per-run and monthly limits, a dry-run estimate, actual usage accounting and an explicit pending queue when a limit is reached. Reuse unchanged assessments and company evidence; recalculate weights locally. Budget amounts remain to be chosen.

## Telegram

The first bot capability is a digest after a manual pipeline run, with counts for collected, evaluated, excluded, pending and failed jobs. Include the best new or materially improved matches, a few component ratings, the main concern, and links to the posting and eventually the dashboard. Unknown eligibility must be obvious.

Allow configurable minimum match, maximum items per digest and whether to include a separate review section. An unchanged rerun should not resend the same jobs. A quiet run can send a compact completion message if enabled. Report a partial or failed run honestly and retry delivery without rerunning paid evaluation. Expose uncertain delivery outcomes rather than promising exactly-once messaging.

Later add Save, Dismiss, Snooze and More details actions, plus an optional command to start a run. Restrict bot commands and delivery to the configured owner/chat. Actions update the same personal shortlist seen in the dashboard. Application submission remains a future discussion.

## Dashboard

The first useful dashboard is a personal review inbox, with:

- Sorting by overall match or any individual rating; filtering by requirements, labels, search segment, date and review status.
- A job detail view showing the summary, rating explanations, evidence, unknowns, original description and application link.
- Save, dismiss, snooze, personal labels, notes and assessment corrections; keep these separate from model judgments.
- Views for new matches, saved jobs, uncertain cases, Germany hybrid roles and exclusions with reasons.
- Run history, evaluation progress, failures, spending and stale assessments; targeted reevaluation within the configured budget.
- Editable criteria and weights, initially through configuration and later through the UI if useful; export the shortlist and its assessments.

Access must require authentication. Public HTTPS hosting is an available later option, with credentials and provider keys kept server-side. Decide access and deployment during design; this plan does not expose a service.

| Option | Fit for this project | What to establish before choosing |
| --- | --- | --- |
| freehire tracking | Potentially reuse saved jobs, stages and private notes. Its API also documents personal AI analysis. | Whether externally computed custom dimensions, sorting and feedback can be represented; account/plan requirements. |
| Existing table/dashboard application | Could provide a quick browse/filter view of our evaluations. | Editing, authentication, custom job details and synchronization effort. No particular product selected. |
| Small custom dashboard | Candidate recommendation because the main workflow depends on our own criteria, evidence and feedback. | Minimum screen set and maintenance cost versus reuse. |

Freehire documents an application board with saved jobs, stages and notes, and authenticated endpoints for tracking and built-in match analysis. I did not establish support for arbitrary externally supplied rating dimensions. Treat reuse as an option to validate, not a confirmed replacement for this inbox. [Tracking features](https://freehire.me/features/tracking), [API reference](https://freehire.me/docs/api).

## Delivery plan and acceptance

| Phase | Deliverable | Acceptance condition |
| --- | --- | --- |
| 1. Criteria and evaluation pilot | Editable profile/rubrics; cheap screening and separate assessment records on stored vacancies. | Add a label/rating without code changes; inspect every decision; compare the existing rules and AI on fresh reviewed jobs. |
| 2. Useful ranked shortlist | Multiple ratings, summaries, explicit match calculation, optional company evidence and budget controls. | Every supported rating has evidence; missing information stays unknown; changing only weights costs no new model calls; unchanged runs reuse results. |
| 3. Telegram digests | Run completion summary and selected new matches to the owner's chat. | Respect thresholds, pending/error states and delivery history; an unchanged run produces no duplicate job alerts. |
| 4. Authenticated inbox | Browse, filter, compare, save and annotate; inspect evidence and evaluation status. | Unauthorized users cannot read private data; manual feedback survives reevaluation; dashboard and bot use the same shortlist. |
| 5. Feedback and optional scheduling | User corrections, preference refinement and scheduled runs if desired. | Changes to criteria are explicit and versioned; scheduled work respects budgets and notification preferences. |

For the AI pilot, use existing reviewed cases for development, then freeze a fresh evaluation sample covering clear matches, exclusions, unknowns, multilingual descriptions, truncation, hybrid/remote contradictions and hidden employers. Review both retained and rejected jobs to find missed opportunities. Report sample counts, incorrect exclusions, irrelevant retained jobs, unsupported claims, review volume, cost and latency. Separate agent-assisted judgments from independent user/human validation; neither model confidence nor agreement with the old rules is ground truth. Set rejection thresholds after this comparison, before routine automatic exclusions and notifications.

The first implementation slice should finish phases 1–2 with a CLI-accessible shortlist, so evaluation quality can be discussed before the delivery interfaces are built.

## Still to discuss

- Product categories the user finds attractive or wants to avoid.
- Relative weights for company-tier factors and the overall match; acceptable compensation and location uncertainty in alerts.
- Monthly/run budget and how much external company research is worthwhile.
- Dashboard reuse versus custom build, public authentication approach, and notification detail level.
- Provider choice, data model, prompts, framework and deployment. Record accepted technical choices as numbered decisions later.

The existing [decisions](index.md) describe the implemented MVP. This draft is the proposed next scope, not a replacement for their implementation history. Automatic applications, CV tailoring, recruiter outreach and broad crawling remain outside this rollout.
