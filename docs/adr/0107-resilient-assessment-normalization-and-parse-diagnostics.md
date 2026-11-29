# 0107: Resilient assessment normalization, schema descriptions, and `answer_json` parse diagnostics

- Status: Accepted
- Date: 2026-11-22

## Context

1. After ADR [0104](0104-portable-strict-schemas-resilient-search-plans-and-400-isolation.md) stripped `maxItems` and `maxLength` from strict OpenRouter wire schemas for portability, `openai/gpt-6-luna` received no wire-level or prompt-level cap on evidence array lengths. On multi-passage postings, it cited every passage for `language_fit = "not_applicable"` (`findings.8.evidence`) and for `unknown` `bonus`/`equity` flags, causing local Pydantic validation (`max_length=5` / `max_length=3`) to reject paid assessments with `too_long` before `validated()` could deduplicate or filter references.
2. User-facing validation errors in `Evaluator.text()` omitted `bonus`, `equity`, and `product_caution` from the allowlisted location field set, collapsing `bonus.evidence` / `equity.evidence` errors into `at evidence`.
3. `object_json()` rejected standalone JSON fences missing a trailing newline before the closing fence and literal control characters inside JSON strings, and collapsed all JSON parse errors into a single `answer_json` diagnostic with no safe sub-reason.

## Decision

1. **Prevent over-citation at the source (`assessment_contract.py`, `evaluation.py`)**:
   - Add portable JSON Schema `description` fields on `PassageReferences` (max 5 unique passage IDs; 1 representative posting passage for `not_applicable`) and `BenefitFlag.evidence` (max 3 unique `p1+` IDs; `[]` when `unknown`).
   - State these caps and absence-citation rules explicitly in the text evaluation prompt and bump `EVALUATOR_VERSION` to `4.5.1` (transparent to cached evaluations under ADR [0101](0101-transparent-evaluator-updates-and-explicit-refresh.md)).
2. **Pre-validation semantic normalization (`evaluation._normalize_assessment`)**:
   - Before `Assessment.model_validate()`, deduplicate and filter `evidence` lists to valid passage IDs (posting-only `p1+` for `bonus`/`equity`/`product_caution`, clearing evidence to `[]` when `value == "unknown"`), prioritizing `p1+` over `p0` if capping to 5 / 3.
   - Deduplicate and cap `concerns`/`questions` at 10, strip ASCII control characters from prose fields, and apply clean word-boundary truncation with `…` strictly as a last resort when a string still exceeds Pydantic's hard ceiling.
   - Keep core semantic validation strict (missing/duplicate criteria, wrong field types, and invalid enums/ranges still fail) and include `bonus`, `equity`, and `product_caution` in user-facing error locations.
3. **Harden and diagnose `answer_json` (`provider_protocol.py`, `evaluation.py`, `search_suggestions.py`, `run_detail.html`)**:
   - Allow standalone JSON fences without requiring a trailing newline before ` ``` ` and parse with `strict=False` to tolerate harmless control characters inside strings, while continuing to reject duplicate keys, trailing prose/data, fragments, non-objects, deep nesting, and non-finite numbers.
   - Raise `ObjectJSONError(ValueError)` with a fixed allowlisted `parse_error` enum (`invalid_text`, `duplicate_key`, `non_finite`, `nesting`, `trailing_data`, `json_syntax`, `non_object`), store it on `Diagnostic.parse_error` without logging raw content, and display it in Run details.

## Consequences

- Eliminates `too_long` rejections on `findings[*].evidence`, `bonus.evidence`, and `equity.evidence` without loosening semantic invariants or wasting paid calls.
- Any future `answer_json` failure immediately reports its exact safe parse-error class in diagnostics and Run details.
