# 0090: Jev → Luna default and assessment contracts

- Status: Accepted
- Date: 2026-11-19
- Extends [0012](0012-verified-assessments-and-stage-caches.md) under the current [0068 contract](0068-prelaunch-current-contract-and-schema.md).

## Context

The owner selected Jev followed by Luna after an authorized paired experiment. The [pre-implementation audit](../../reports/jev-luna-default-audit-2026-11-19.md) confirmed both stages receive the same frozen CV/profile/posting context, but found gaps in typed outputs, evidence handoff, custom question IDs and posting completeness.

## Decision

New settings default to Jev 1.14 screening and GPT-6 Luna verification/summaries, with automatic exclusion off. Preserve existing saved choices, queued settings snapshots, history, corrections, spending and encrypted credentials. No SQL migration, deployment-time account rewrite or implicit paid work is introduced.

Build Luna's schema from active criteria and current passage IDs. Each criterion has an exact ID and valid value type: requirements met/unmet/unknown, exact stock optional checks additionally not_applicable, ratings 0–10/null, labels configured options/null. Require the exact finding count and validate the complete unique ID set and value types on the server. Persisted Assessment/history schemas remain compatible with older partial/null findings. Newly invalid paid responses remain pending with charges, screening and retry barriers retained; there is no automatic retry.

Use shared citation-schema definitions and hand off only exact current passage IDs, removing source copies and inactive findings without mutating screening history. Luna still receives the original bounded posting and CV, and verifies rather than endorses screening. Citations prove provenance, not semantic accuracy or employer honesty.

Escape generated evidence-question names when they collide with custom criterion IDs, using a leading-underscore namespace unavailable to user criteria. Ordinary question names remain unchanged. Disclose known truncation/trailing ellipses in shared context and prevent incomplete postings from establishing neutral requirement absence. Clarify explicit worldwide remote permission, mandatory-attendance contradictions and the difference between role scope and omitted technologies. Preserve custom rubrics and the independent CLI.

Increment final/screening semantic versions to 4.2.0/3.2.0. Keep owner-scoped independent caches and local weights. Earlier assessments remain readable history and only normal authorized work can reevaluate them.

## Consequences

The existing high-confidence evidenced-failure gate can still skip Luna; this default does not guarantee two requests per vacancy. Unknowns remain reviewable, automatic exclusion stays off, and spending, cancellation, personal-decision stops and reservation checks remain authoritative. Existing default-looking saved settings cannot safely be distinguished from deliberate choices, so they are retained.

The strict annual-base-pay evidence policy is unchanged. Neither a model change nor these schema fixes promote gross/unspecified/nonannual/foreign compensation to confirmed comparable base pay. The earlier live comparison used preceding prompt versions, so its percentages do not validate revised prompt quality. Further live quality validation requires an explicit pilot.

Protocol sources: [TypeSafe state/questions](https://docs.typesafe.ai/api/system-one), [OpenRouter Jev routing](https://openrouter.ai/docs/guides/community/typesafe-sdk), [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs).
