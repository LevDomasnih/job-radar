# 0072: Sol search generation

Status: Accepted

Date: 2026-11-18

## Context

Search generation is an occasional explicit task whose title coverage matters more than minimum per-request cost. The initial Luna/Sol pilot used Sol at low effort, with no worked examples and title/category rules that were partly absent from its output schema. It does not establish medium/high-effort performance. The owner chose GPT-6.2 Sol at medium reasoning with a clearer contract; high effort remains unevaluated.

## Decision

New `suggest_searches` intents freeze `search_generation_model=openai/gpt-6.2-sol` without replacing `openrouter_model`. The search-only reviewed route has input/output routing ceilings of $2/$10 per million tokens, medium reasoning and excluded returned reasoning. It is absent from vacancy-review model choices. Account review settings, both paid vacancy keys and historical settings remain unchanged. The additive nullable snapshot field is not editable through account forms. Historical snapshots without it retain their original Luna route and label. Previously valid drafts remain readable, editable and applicable under the same profile/plan guards: changing the generator alone does not mislabel the profile as changed or invalidate a draft. Existing active searches remain active.

Use the existing OpenRouter Chat Completions transport with strict structured output. Title item length/character constraints and reviewed category enums now appear in the same Pydantic schema used for application validation. Names, purposes and summaries must contain readable text. Keep downstream business validation for case-insensitive duplicates, operators and compiled-query bounds. Do not relax query syntax to accommodate model output.

Keep the task prompt explicit about target roles, supported adjacent work, title-word matching, search breadth and preference ownership. Add three synthetic worked examples: teaching-to-learning-design, English/German mechanical-design titles and UX/UI title alternatives. Explain that examples are not candidate evidence and must not be copied into unrelated profiles. The full source API is deliberately server-owned; the model produces role groups only. No MCP, tools, arbitrary endpoints, browsing or iterative paid repair is introduced.

Allow at most 6,000 output tokens, including reasoning; the existing reservation covers that full allowance at the search route's prices. Preserve owner budget checks, fixed transport deadlines, no fallback, no paid retry, charged/uncertain usage accounting, read-only bounded source previews and explicit Preview → Use this search. Normal profile or preference saves never generate or apply anything. Advanced remains available for manual adjustments after generation and after applying a plan.

## Consequences

Generation costs more than Luna and uses a conservative budget reservation, especially with long CVs. Insufficient allowance stops before a paid request. Higher reasoning effort is not a proven quality improvement and is not enabled speculatively. The application still handles refusal, truncation, provider errors and invalid output without applying or automatically repairing a plan.

The [historical comparison](../../reports/search-model-evaluation-2026-11-18.md) retains every attempt and charge. The updated [pilot helper](../../scripts/evaluate_search_models.py) compares Luna without reasoning and the new Sol medium configuration, using a fresh synthetic database, existing development credential only on explicit `--live`, bounded reservations and no source requests. Its new output records the revised configuration separately from the historical low-effort reports.

This extends [0071](0071-automatic-search-setup-checklist.md) and supersedes only the generator-model choice in [0054](0054-profile-based-search-suggestions.md)/[0055](0055-explicit-discovery-preferences-and-split-notes.md). The [official Sol model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-sol) confirms Chat Completions, structured outputs, reasoning and token prices; OpenRouter-specific request compatibility is checked through the pilot rather than inferred from OpenAI's native endpoint.
