# 0120: Recommendation quality contracts, role duration preference and Luna low reasoning

- Status: Accepted
- Date: 2026-11-28
- Extends [0053](0053-soft-product-review-and-equity-preference.md), [0061](0061-shared-working-and-posting-languages.md), [0062](0062-location-fit-without-relocation-or-visa.md), [0066](0066-known-evidence-ranking-and-default-checks.md), [0090](0090-jev-luna-default-and-assessment-contracts.md), and [0114](0114-collection-isolation-and-evaluation-quality-guards.md).

## Context

Production review surfaced five systematic recommendation-quality failures:
1. **Product anti-interest over-generalization**: Narrow anti-interests such as *"old-school banks"* were broadened to the entire finance sector, falsely flagging cryptocurrency exchanges and modern fintech clients as `product_caution: yes` (even when the product's specific nature was unclear) and demoting matches into **Needs human review** at any confidence `> 0`.
2. **Hedged foreign-remote `Location fit`**: Worldwide remote discovery intentionally collects global remote postings, but `SIMPLE_LOCATION_INSTRUCTIONS` omitted an explicit `unmet` rule and defensive wording caused non-reasoning models to soften explicit foreign-only restrictions (e.g., *"limited to South Africa"* for a Germany destination) into `unknown` (**Needs human review**) instead of `unmet` (**AI mismatch**).
3. **Impossible-to-mismatch `language_fit`**: Both `LANGUAGE_INSTRUCTIONS` and `evaluation.validated()` forced every `language_fit == "unmet"` back to `"unknown"`, even when the user explicitly selected their working languages in Search preferences and a posting required an unlisted mandatory language (such as Chinese).
4. **Disconnected `employment_types` and missing role-duration check**: `discovery.effective_searches()` propagated `posting_languages` from Search preferences but ignored `employment_types`, per-query checkboxes in Search setup → Advanced diverged from Search preferences, and AI evaluation had no criterion checking employment type or fixed-term contracts (e.g., *"Backend (Java) Engineer - 1 Year Contract (Fully Remote)"* tagged `full_time` upstream).
5. **Reasoning-disabled Luna reliability**: With Jev brief-skipping retired under [0114](0114-collection-isolation-and-evaluation-quality-guards.md), GPT-6 Luna running with `reasoning: {"enabled": False}` suffered occasional malformed JSON output and nuanced boundary slips.

## Decision

1. **Role duration preference and shared `employment_types`**:
   - Add `SearchPreferences.contract_duration: Literal['any', 'unlimited', 'limited'] = 'any'` in `/preferences/search`, defaulting to `'any'` (`All roles`) for backwards compatibility with `snapshot_version: 1` (no SQL migration). Omit default `'any'` from `filtering_context()` so unchanged accounts keep stable cache fingerprints.
   - Make `settings.search_preferences.employment_types` authoritative across all active queries in `discovery.effective_searches()`, Search setup summaries (`web/search_setup.py`), and `/searches` saves (`web/workspace_routes.py`), replacing the per-query employment-type checkboxes in `_search_advanced.html` while still rejecting invalid legacy values (e.g., `fellowship`) with HTTP 400.
   - Add a built-in **`employment_fit`** (*Employment & duration fit*) requirement criterion enabled by default, automatically dormant (`dormant_criterion()`) and omitted from prompts, schemas, scoring, and detail views whenever both `employment_types == []` and `contract_duration == 'any'`. When active, it checks title, posting body, and `p0.employment_type`, treating fixed-term/temporary/freelance/B2B contracts (e.g., *"1 Year Contract"*, *"befristet"*) as limited duration even when also described as full-time (40h/week), and allowing `not_applicable` on complete postings with no conflicting cue when `unlimited` duration or `full_time` is requested.
2. **Closed-world `language_fit` when working languages are selected**:
   - When `settings.search_preferences.languages` is non-empty, treat `working_languages` (plus explicit CV/additions) as the candidate's complete set of working languages: any mandatory human language absent from both returns **`unmet`** (**AI mismatch**), and `evaluation.validated()` preserves `unmet` instead of clamping it to `unknown`.
   - When `settings.search_preferences.languages` is empty (CV-only mode), keep the open-world `unmet → unknown` safety clamp so CV omissions stay reviewable.
3. **Unambiguous `Location fit` while preserving worldwide remote collection**:
   - Keep worldwide remote discovery unchanged in `locations.py`.
   - Rewrite `SIMPLE_LOCATION_INSTRUCTIONS` with explicit `met` / `unmet` / `unknown` boundaries: explicit remote country/region restrictions excluding all selected remote destinations (e.g., *"Remote - South Africa"* for a Germany destination) are `unmet` regardless of `remote_excluded_countries`; bare *"remote"* / *"fully remote"* without stated country/region or explicit worldwide/anywhere permission stays `unknown`, never `met`. Retain the `p0`-only safety guard against dirty listing metadata establishing `unmet`.
4. **Precise `product_caution` matching, confidence gate and `crypto / web3` category**:
   - Rewrite `PRODUCT_CAUTION_INSTRUCTIONS` to forbid broadening narrow sub-sectors (e.g., *"old-school banks"*) to an entire parent industry (modern fintech or cryptocurrency exchanges) and require `unknown` (never `yes`) when the product or unnamed client is unclear.
   - Require `confidence >= 0.75` (`PRODUCT_CAUTION_THRESHOLD`) in `models.score()` before a `product_caution: yes` finding raises a Review caution.
   - Add `crypto / web3` to default `product_category` label options.
5. **Structured evaluation prompt, transparent built-in upgrades and Luna `low` reasoning default**:
   - Refactor `evaluation.context()` instructions into structured Markdown sections (`Core Evidence & Trust Rules`, `Candidate Profile Context`, `Built-in Criterion Decision Rules`, `Product Anti-Interests`).
   - Transparently upgrade exact untouched legacy stock strings (`LEGACY_LOCATION_INSTRUCTIONS`, `LEGACY_LANGUAGE_INSTRUCTIONS`, `LEGACY_PRODUCT_CATEGORY_OPTIONS`) and append `employment_fit` for standard default-based accounts in `Settings.unique()`, while preserving any user-customized instructions verbatim.
   - Add `Settings.openrouter_reasoning: Literal["none", "low"] = "low"` (excluded from Jev `screening_config()` so Jev caches remain shared). Based on the authorized 3-arm live comparison ([evaluation-quality-comparison-2026-11-28.md](../../reports/evaluation-quality-comparison-2026-11-28.md)), keep **`Jev 1.14 → GPT-6 Luna`** as the default pipeline and enable **`reasoning: {"effort": "low", "exclude": True}`** on Luna (`MAX_OUTPUT = 6000`), which achieved **24/24 cases (100%)** and **0 errors** at **+\$0.00080 (+2.9%)** over 24 postings versus reasoning off.
   - Bump `EVALUATOR_VERSION` to `5.0.0` and `SCREENING_VERSION` to `4.0.0` (transparent under [0101](0101-transparent-evaluator-updates-and-explicit-refresh.md); no automatic paid re-runs).

## Consequences

- Foreign-only remote postings, unlisted mandatory languages (when working languages are configured), and limited-duration contracts (when unlimited duration is selected) classify directly into **AI mismatch** instead of cluttering **Needs human review**.
- False-positive finance/crypto cautions against *"old-school banks"* stop firing while real traditional-bank, gambling, and adtech overlaps remain flagged for human review.
- Existing accounts keep historical assessments intact with zero SQL migration; new evaluations automatically benefit from the upgraded prompts and `low`-reasoning Luna verification.
