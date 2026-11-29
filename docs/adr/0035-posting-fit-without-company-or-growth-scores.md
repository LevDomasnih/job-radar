# 0035: Rank advertised fit without company or growth predictions

Status: Accepted

Date: 2026-11-13

Supersedes: automatic company/growth scoring in [0021](0021-retire-automatic-company-research.md) and ranking precedence in [0022](0022-private-company-marks.md).

## Context

Automatic company research was retired because reliable company coverage was unavailable. Four default company ratings still appeared in ranking priorities and AI questions, although unavailable values were dormant. Requiring personal employer ratings before vacancy processing would defeat discovery. Job advertisements are incomplete, biased and potentially misleading sources; growth, learning, mentorship, promotion and culture promises cannot establish workplace outcomes.

## Decision

Retire the exact built-in IDs `company_engineering`, `company_career`, `company_compensation`, `company_prestige` and `career_growth` from current criteria, both AI stages, weighted ranking and processing priority. Do not replace growth with another prediction score. Default numeric dimensions are technical fit to the advertised stack/scope, disclosed comparable annual base-pay fit, and product interest when configured and supported. Eligibility requirements and descriptive labels remain. Other user-created criteria and their rubrics/weights remain configurable.

Treat every posting/metadata passage as an unverified employer or recruiter claim. Both Jev and text instructions require attributed summaries, uncertainty for missing/vague/conflicting information and interview questions for material promises. No promise about growth, teams, learning or culture may improve any rating. Technical-fit output needs a direct posting passage; title/metadata or company notes alone cannot establish role scope. This provenance check cannot prove a passage's truth or the model's interpretation. The website and new Telegram digests explicitly label results as fit to unverified posting claims. Extraction confidence is not confidence in employer honesty.

Company labels, notes and optional personal numeric opinions remain private application annotations. They never enter prompts, ranking, queue priority or effective corrections. Existing personal ratings remain editable in a collapsed optional section and retained in account exports/snapshots. Explicit vacancy corrections to active criteria continue to work. Keep `company_tier` as an always-null compatibility field; remove the live tier display.

Migration 021 removes only the five exact criteria from current settings, preserving all other preference fields, criterion order/rubrics/weights and timestamps. It leaves credentials, master keys, personal company/job annotations, evaluations, queued/completed run configurations, usage and deliveries unchanged. The settings reader strips retired IDs from old configurations before execution; an active-criteria filter also guards mutable in-memory objects. Retired IDs cannot be recreated through the criterion form.

Evaluator 3.6 and screening 2.6 invalidate previous interpretations without starting work. Old assessments remain in history; live views use the existing pending rules baseline until explicit reevaluation. A new run uses the new rubric. Completed result/delivery snapshots are never recalculated.

## Consequences

A user can process jobs without supplying company information or endorsing employer promises. Default ranking has fewer unsupported dimensions and fewer AI questions. Match expresses preference fit to advertised claims, not a factual certification or a prediction of satisfaction. Users confirm real responsibilities, pay, team practices and career prospects during their application process. Missing salary or product details can still leave relevant dimensions unknown. No browsing, scraping, new provider, paid retry, automatic notification or additional environment setting is introduced.

Current scoring defaults and the separate language/optional education checks are refined by [0066](0066-known-evidence-ranking-and-default-checks.md); archived snapshots retain their original policy.
