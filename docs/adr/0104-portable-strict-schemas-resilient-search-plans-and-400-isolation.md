# 0104: Portable strict JSON schemas, resilient search plan normalization, bounded passages, per-job HTTP 400 isolation, and non-sticky Overview alerts

- Status: Accepted
- Date: 2026-11-22

## Context

1. `strict_schema()` forwarded Pydantic validation keywords (`default`, `title`, `pattern`, `minLength`, `maxLength`, `minItems`, `maxItems`, `minimum`, `maximum`) inside `response_format.json_schema` with `strict: True` and `require_parameters: True`. Providers behind OpenRouter reject non-core JSON Schema keywords in strict mode with HTTP `400`, even though Pydantic validates every constraint locally after parsing.
2. Long postings (up to 48,000 characters) produced up to 40 passages (`p1..p40`), bloating both text `PassageReferences` enums and Jev `/v1/systemone` evidence choice lists.
3. HTTP `400` during `jev`/`text` vacancy evaluation raised systemic `ProviderError`, aborting an entire run on a single awkward posting instead of using the existing per-job `JobAssessmentError` + 3-consecutive-failure circuit breaker.
4. Search generation (`search_suggestions.py`) ran `openai/gpt-6.2-sol` at `medium` reasoning under `max_tokens: 6000` (where reasoning tokens share `max_tokens`), rejected whole drafts on harmless formatting quirks (whitespace, parenthetical acronyms like `(SRE)`, slash-separated titles like `UX/UI Designer`, lowercase `"and"`, or duplicate terms/categories/groups), and collapsed truncation/refusal/schema failures into a generic `diagnostic('schema')` message.
5. Overview's `"Your last run needs attention"` notice stayed visible while a replacement run was active or after a newer run was cancelled/interrupted, and omitted the failed run's timestamp.

## Decision

1. **Portable strict wire schemas (`providers.strict_schema`)**: strip unsupported JSON Schema keywords (`default`, `title`, `pattern`, `minLength`, `maxLength`, `minItems`, `maxItems`, `minimum`, `maximum`) on schema objects (while preserving property names under `properties` and definition names under `$defs`) so `strict: True` stays portable across OpenRouter providers while local Pydantic models and `validate_findings()` enforce all length, count, range, and pattern rules.
2. **Bounded passage count (`evaluation.context`)**: adapt passage chunk size above 24,000 characters (`max(1200, ceil(len(text) / 20))`) so postings up to 48,000 characters stay at `<= 20` passages without dropping text.
3. **Per-vacancy HTTP 400 isolation (`evaluation.Evaluator.request`)**: raise `JobAssessmentError` for unbilled HTTP `400` on `jev`/`text` stages so a single problematic posting does not kill the batch, while 3 consecutive failures (or any billable `400` with `usage`) still halt systemic issues. Keep `ProviderError` for `search`, `404`, and `422`.
4. **Resilient & observable search plan generation (`search_suggestions.py`)**:
   - Raise `SOL_MAX_OUTPUT` to `12000` for `openai/gpt-6.2-sol` (accounting for medium reasoning tokens in both the request and upfront budget reservation).
   - Normalize harmless model formatting before `RolePlan` validation (trim/collapse whitespace, expand parenthetical acronyms and slash-separated title pairs, strip harmless `,`/`&`/`/` separators, allow lowercase English `"and"` while still rejecting uppercase boolean operators `OR`/`AND`/`NOT`, `:`, quotes, blank names, and unknown categories, and deduplicate terms/categories/role groups).
   - Record granular diagnostics (`finish`, `refusal`, `empty_content`, `answer_json`, `schema` with `schema_metadata(exc)`) and report output-limit truncation clearly.
5. **Non-sticky Overview failure notice (`workspace_routes.py`, `overview.html`)**:
   - Inspect the latest finished run across `('complete', 'partial', 'failed', 'cancelled', 'interrupted')` ordered by `COALESCE(ended_at, created_at) DESC`, show the banner only when that latest run is `partial`/`failed` with a `failure_code` AND no `active_run` is running, and display the failed run's UTC timestamp.

## Consequences

- Eliminates schema-keyword HTTP 400 rejections across OpenRouter providers without relaxing any local validation or Freehire query safety checks.
- Prevents single-posting HTTP 400s from aborting multi-job runs, reduces `Generate from profile` false rejections and truncations, exposes actionable diagnostics in Run details, and clears stale Overview banners as soon as a newer run starts or finishes.
