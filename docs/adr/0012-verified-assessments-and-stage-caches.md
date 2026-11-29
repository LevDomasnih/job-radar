# 0012: Verify screening and cache stages independently

- Status: Accepted
- Date: 2026-11-09
- Supersedes the unchanged-screening-summary policy in [0006](0006-durable-budgeted-ai-and-delivery.md) and [0010](0010-development-bootstrap-and-openrouter.md); provider selection remains governed by [0011](0011-openrouter-only.md).

The company-source policy is extended by [0017](0017-company-product-evidence-library.md), which adds typed public research/private overlays and narrower library evidence gates. Other verification and stage-cache decisions remain in force.

## Context

An authorized live pilot exposed unsupported compensation comparisons, company-reputation ratings inferred from vacancy text, and mistaken Jev requirement findings. A text stage that only explained those findings could identify mistakes in prose while preserving incorrect numerical results. Changing the text model also repeated paid screening unnecessarily.

## Decision

Treat Jev as preliminary screening. When text verification is enabled, request a complete structured assessment that checks and can correct every finding against the supplied passages, alongside a concise summary, concerns and questions. Preserve the preliminary assessment independently. Skip the paid verification only for evidenced requirement failures meeting the configured confidence threshold; disabling automatic rejection still leaves these jobs reviewable. Confidence remains an uncalibrated model signal, not proof of accuracy.

Enforce built-in evidence constraints on both stages: company ratings require account-supplied employer-source passages, compensation fit needs comparable annual base pay in the target currency, and discovery metadata alone cannot establish either eligibility or ineligibility. Unconfigured product interest is dormant in weighted match/coverage unless manually overridden. This distinguishes an unset preference from missing employer evidence. Sources themselves are not independently verified.

Use a separate screening key/configuration in the existing account-scoped evaluations table. Exclude text model, summary toggle, verification threshold, weights and budgets from that key. Retain source, profile, criteria, Jev model and evaluator/rules versions. Final keys/configuration include the verification threshold when it changes second-stage routing. Both preliminary and final records appear in assessment history. No database migration is needed. Screening prompt/validation changes require bumping both screening and final evaluator versions; final-only changes bump the final version.

Bound prose length in the prompt, retain strict JSON-schema validation, and report only safe schema field names/error types when validation fails. Never include upstream bodies, input values or credentials in errors. Failed or uncertain paid calls are not automatically replayed; usage remains accounted and work stays pending.

## Consequences

More capable text models can correct weak first-pass judgments instead of repeating them. Full structured output costs more than a brief alone; independent screening reuse and confirmed-failure gating limit duplicate work. Existing assessments remain as history and become stale under the new final evaluator version. Company factors and compensation will often be unknown until adequate sources are supplied. The pilot is a small Codex-assisted development sample, not independent human validation or a production-quality guarantee. See the [pilot report](../../reports/ai-pilot-2026-11-09.md) for measured outcomes and limits.
