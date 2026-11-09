# Text verifier comparison — 2026-11-09

DeepSeek V4 Flash completed all ten cases for **48% less reported text-stage cost** than Luna, with different evidence-quality weaknesses. Luna remains the default; DeepSeek is an available budget option with the existing evidence guards and manual review. Qwen3.8 Flash could not be evaluated for quality in this run: both attempted cases returned HTTP 429. No model settings in the existing Dev bot or production accounts were changed.

[Machine-readable observations](cheap-model-comparison-2026-11-09.json).

## Method and scope

Freeze a ten-vacancy sample and reference expectations before calls. Four cases come from the earlier pilot; six add an EU-remote title without description confirmation, computer-vision research, UK analytics, an AI/backend agency and two truncated postings. Use an isolated development account/database with the existing test OpenRouter credential and a **$0.10 total cap**, including uncertain reservations. Reuse only the public vacancy rows; copy no account assessments, notes or employer evidence from another tenant. No fresh collection or Telegram messages.

Compute ten new Jev screens for this account, then reuse the same screen, profile, criteria, source passages and production text prompt/schema for each verifier. Force text verification for equal paired case coverage; none of these Jev screens in fact met the normal high-confidence failure gate. Rotate model order between cases. Keep production routing requirements, price ceilings, reasoning setting and output limit. Make a single request per attempted model/case pair. Record HTTP request duration independently of Jev, queue waits and other stages.

The references are Codex-assisted and not independent human ground truth. There are 24 requirement/work-mode checks across ten cases. Engineering scope for the research case is deliberately ungraded because the rubric boundary is ambiguous. Company evidence and product interests are absent, and all pay is absent or incomparable under the existing rules. Server guards forcing unknown must not be credited as model knowledge.

## Observations

| Text model | Completed / planned | Reported text-stage cost | Median successful HTTP duration | Agreement with frozen references |
| --- | ---: | ---: | ---: | ---: |
| Luna | 10 / 10 | $0.00990875 | 6.40 s | 22 / 24 |
| DeepSeek V4 Flash 0731 | 10 / 10 | $0.0051479568 | 6.83 s | 22 / 24 |
| Qwen3.8 Flash | 0 / 10; two attempted | Unknown; $0.0208674 reserved | Not comparable | Not assessed |

The ten shared Jev screens cost **$0.003065076**. Jev + Luna totals **$0.012973826**; Jev + DeepSeek totals **$0.0082130328**, a **36.7% reduction** for these paired cases. Across the whole experiment, reported charges are **$0.0181217828** plus **$0.0208674** held for uncertain Qwen requests: **$0.0389891828** application-accounted, below the cap. Reservations are not confirmed charges, and missing charge reports are not proof of free requests.

Qwen's first case returned HTTP 429. After inspecting it and waiting 120 seconds, a supervised continuation used a different case, which also returned HTTP 429. The remaining eight Qwen cases were not attempted; neither failed pair was replayed. The public endpoint listing showed two Alibaba route tags at the same listed prices, rather than another upstream provider to validate. This establishes a current availability limitation, not a general Qwen reliability or quality ranking. The earlier five-case pilot remains historical evidence that Qwen has worked before.

The observed durations are isolated requests from one small sequential experiment, with provider selection unpinned. They are not population latency or throughput estimates.

## Evidence quality

- Both text models returned ten accepted structured assessments and corrected weak Jev findings. Jev alone matched 14/24 frozen checks; this small, selected sample does not establish its accuracy or calibration.
- Luna labelled the UK-only recruiter's remote-first role with quarterly London meetups as hybrid; the reference used remote. This is an attendance-policy ambiguity, not an independently established model error.
- Luna kept a posting headed Remote UK at unknown German eligibility; the reference treated that as ineligible. Both prevent an unconditional eligible match. Independent user adjudication is still needed.
- DeepSeek returned an engineering-scope finding for the AI/backend agency without accepted source IDs; validation correctly made it unknown. Its text reasoning described relevant work, but the evidence interface was incomplete.
- DeepSeek treated a truncated infrastructure-architect posting as outside scope because hands-on software work was not established. The frozen reference and Luna kept it unknown. Lack of detail should not establish a negative requirement result; its 0.8 confidence remained below the configured automatic-rejection threshold.
- Before validation, DeepSeek supplied **five numerical employer ratings** despite no company sources. Existing guards removed all five. Luna supplied none. Some DeepSeek rating values were the literal string `unknown`; these are not counted as invented numerical ratings. Neither model supplied a numerical compensation rating. Final company/pay/product guard checks passed for all twenty text assessments because the server enforces them.

Reference agreement therefore gives neither model a clear quality win. Keep the guards and automatic exclusion disabled while the user reviews uncertain cases. DeepSeek's lower cost is useful; Luna was more conservative about unsupported employer reputation and truncated role scope here. No direct text-only versus Jev-plus-text comparison was performed, so this does not establish that two stages save money.

## Price verification and recommendation

The OpenRouter catalog read during this experiment listed starting input/output rates per million tokens of Luna **$0.10/$0.50**, DeepSeek **$0.0434/$0.30**, and Qwen **$0.15/$0.47**. Provider routing, caching and output length affect the actual charge. Qwen is therefore not automatically cheaper than Luna for an input-heavy workload. The application's existing routing ceilings are higher conservative limits, not promises of the cheapest available route.

Use Luna as the current default and offer DeepSeek through the existing dashboard selection for budget-focused supervised use. Revisit Qwen after its route is available. Prioritize a human-reviewed held-out sample before treating any score or rejection threshold as calibrated.

Sources: [OpenRouter model catalog](https://openrouter.ai/api/v1/models), [DeepSeek model](https://openrouter.ai/deepseek/deepseek-v4-flash-0731), [Qwen model](https://openrouter.ai/qwen/qwen3.8-flash), [error handling](https://openrouter.ai/docs/api_reference/errors-and-debugging). Prices and availability are observations on the report date.
