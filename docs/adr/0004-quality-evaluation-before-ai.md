# 0004: Evaluate discovery quality before adding AI

The AI deferral is superseded by [decision 0006](0006-durable-budgeted-ai-and-delivery.md). The distinction between calibration and independent validation remains applicable.

- Status: Accepted
- Recorded: 2026-11-08

## Context

The first question is whether freehire supplies enough suitable vacancies for this candidate. A high retrieval count alone does not establish useful coverage, correct remote eligibility or accurate application links.

## Decision

Collect a bounded, recent sample across ten configurable segments, then repeat ingestion to verify idempotency. Use the full-description agent-search endpoint, title operators and facets. Check ignored parameters/values, response schemas and pagination echoes, while treating accepted filters as distinct from reliable enrichment.

Report collection, overlap, classification, location, salary/completeness and API-error statistics. Review at least thirty jobs sampled randomly within segment/relevance strata and inspect leading relevant candidates. Preserve sample identities, written assessments, original-source checks where accessible, false positives and potential false negatives. Include real vacancy references without inventing missing attributes.

Keep generated statistics separate from editorial notes and dated experimental findings. Do not equate a possibly-relevant retention rate with verified usefulness, or a calibration review with independent validation. Do not claim market recall without an independent ground-truth dataset.

Defer LLM evaluation, embeddings, notifications, dashboards and additional crawlers. A later evaluator can consume persisted descriptions and write separate versioned assessments; it should be tested against a fresh reviewed dataset before notifications depend on it.

## Consequences

The first iteration produces source-quality evidence and a reusable local job pool. Conservative geography and incomplete source bodies leave many cases unresolved. Review and provenance checking remain necessary; report generation alone cannot create qualitative judgments for new jobs.

The initial sample suggested freehire is useful for bootstrap intake but insufficient as the sole trusted primary source for this candidate. That is an experimental finding, not an architectural guarantee; see the dated [quality report](../../reports/ingestion-quality.md). Future discovery or rule changes need a new evaluation.
