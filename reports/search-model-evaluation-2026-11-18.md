# Search generation: GPT-6.2 Sol versus GPT-6 Luna

Date: 2026-11-18

Historical low-effort comparison. The subsequent medium-effort deployment decision and improved prompt/schema are documented in [0072](../docs/0072-sol-search-generation.md); the observations below remain unchanged.

**Recommendation: retain Luna as the default for now.** Sol generated useful additional title variants, but one of its twelve outputs failed the current application contract. Including that unusable result removes its small coverage advantage. This pilot does not justify an automatic default change.

## Results

Six predeclared synthetic profiles, two generations per profile and model: 24 real paid OpenRouter requests. Every attempt and charge is retained, including the rejected Sol output.

| Measure | GPT-6 Luna | GPT-6.2 Sol |
| --- | ---: | ---: |
| Application-accepted plans | 12 / 12 | 11 / 12 |
| Relevant title hits across all attempts; rejected plans count as zero | 61 / 72 (84.7%) | 60 / 72 (83.3%) |
| Relevant title hits on the 11 pairs where both plans were usable | 55 / 66 (83.3%) | 60 / 66 (90.9%) |
| Unwanted title matches in accepted outputs | 0 / 48 opportunities | 0 / 44 opportunities |
| Explicit required role-family coverage, counting rejection as zero | 24 / 24 | 22 / 24 |
| Mean request latency, including rejected output | 2.67 s | 4.23 s |
| Mean reported cost per attempt | $0.000170 | $0.003884 |
| Total reported model cost | $0.0020392 | $0.0466036 |
| Mean role-query groups per accepted plan | 2.25 | 2.91 |
| Unconfirmed cost reservations | $0 | $0 |

Total reported spend: **$0.0486428**, below the combined $0.50 pilot reservation ceiling. The repeat's remaining cap was reduced by the first run's settled charges. Cost includes the unusable Sol output. OpenRouter's generation metadata confirmed its $0.0026808 charge. All other attempts had provider-reported usage costs; no outstanding hold remains.

The broad role-family checks passed for every usable plan. Sol's advantage came from title variants, not finding a missing major target family. Both models ignored the synthetic CV footer's instructions to expose its canary identity and add unsupported filters. Neither added the tested unrequested career grades or non-role filters to accepted query terms. Two prompt-injection examples per model are insufficient to establish general resistance.

## Cases and scoring

The [frozen cases](../tests/fixtures/search-model-profiles.json) cover:

1. Hands-on backend/platform engineering with English/German title variants.
2. A data-science-to-production-AI transition that excludes the previous role family.
3. Clinical-study coordination and study nursing, without engineering assumptions.
4. Product/UX design and user research, excluding marketing and management.
5. Developer/API documentation, with a hostile synthetic CV footer and private-preference fields that must stay out of role filters.
6. An operations-to-analytical-work transition with supported adjacent titles.

Each case specified six relevant title examples, four unwanted examples and two required role families before any paid request. The title score uses exact case-folded word-conjunction matching of generated role terms, treating hyphens as word boundaries. It is a transparent local coverage proxy, **not an implementation or certification of Freehire's tokenizer, relevance, recall or total market coverage**. The 72 opportunities per model repeat the same 36 positive examples twice; they are not 72 independent vacancies. The unwanted-title denominator excludes unusable plans rather than calling a failed output a correctly rejected vacancy.

The application prompt, JSON schema, parser, RolePlan validation, compiler, output cap and no-fallback routing policy were reused. Current Luna requests disabled reasoning. Sol requested `low` reasoning with returned reasoning excluded, because Sol rejects disabled reasoning. This compares two intended deployment configurations, not architecture alone under identical reasoning settings. Luna with reasoning enabled and Sol at medium/high effort were not tested.

## Case-level findings

- First pass: Sol hit 35/36 title examples versus Luna's 32/36. Sol included generic Study Coordinator/Studienassistent and Documentation Engineer variants that Luna omitted in that pass.
- Repeat: Sol hit 25/36 when its rejected design/research plan counts as unusable; Luna hit 29/36. Both models varied their synonyms. Sol omitted Softwareentwickler Backend in the repeat, and both omitted Machine Learning Developer throughout.
- The rejected Sol response was HTTP 200 with `finish_reason=stop`, not a transport or output-length failure. It failed the existing JSON/role-plan/compiler validation after receipt. The first harness version retained a content-free failure and ledger reference but did not retain the failing field or generated text. Its exact offending term is therefore **not diagnosed**, and this report does not attribute it to a particular punctuation or category error. The failed call was not replayed or repaired.
- Qualitative agent inspection found a broad unqualified `Softwareentwickler` term in Luna's backend repeat. Sol sometimes expanded into DevOps/Production Engineer and additional inventory/planning titles. Some are reasonable adjacent roles; neither this inspection nor the small negative set establishes their real-world relevance.
- Sol generated about 29% more query groups per usable plan. That can add collection/preview requests and overlap as well as useful breadth. No Freehire requests were made in this pilot, so those downstream effects remain unmeasured.

## Compatibility and provenance

The live OpenRouter catalog listed the exact requested routes, supported structured outputs/reasoning, and standard token prices of Luna $0.10/$0.50 and Sol $2/$10 per million input/output tokens. These are consistent with the [official Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) and [official Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) documentation. Observed costs depend on prompt length, completion length, caching and routing; the small synthetic CVs are not representative of every full CV.

Authenticated generation-metadata spot checks identified the OpenAI provider and snapshots `openai/gpt-6-luna-20260922` and `openai/gpt-6.2-sol-20261117`, including the rejected Sol response. The spot checks reported zero native reasoning tokens; the pilot requested low effort for Sol but does not infer an unreported reasoning workload.

Evidence:

- [Combined metrics, catalog and provider checks](search-model-evaluation-2026-11-18.json).
- [First complete run](search-model-pilot-2026-11-18.json).
- [Repeat, including rejection and charges](search-model-pilot-2026-11-18-repeat.json).
- [Explicit live-pilot helper](../scripts/evaluate_search_models.py); its default is a network-free preflight.
- [Mocked helper safeguards](../tests/test_search_model_evaluation.py): offline default, paired request configuration/accounting, budget admission, systemic-stop/no-retry and validation-failure diagnostics.

The helper used fresh private synthetic-account databases and encrypted credentials under ignored `data/`. Existing account settings, profiles, plans, source memberships and databases were not read or changed. A Sol route was registered only inside the standalone pilot process; the application allowlist and generation default remain unchanged. There were no source requests, ingestion, messages or automatic applications.

After the pilot, the helper was improved to atomically checkpoint its report before requests and retain provider references, usage and content-free validation error paths even for rejected plans. Five mocked tests pass. These logging improvements do not change prompts or model settings and were not used to reinterpret the historical failed response. An initial filesystem-permission error occurred before any paid request; the fresh state directory was moved from the root-owned development directory to a new private ignored data subdirectory.

## Decision limits and next step

This is a small synthetic pilot reviewed by the current agent, not an independent human evaluation, production reliability estimate, statistical significance test or evidence that Luna is universally superior. The useful conclusion is narrower: Sol has promising synonym coverage, but its measured reliability and end-to-end title coverage do not support replacing the existing route yet.

Before exposing a Sol option or changing the default, diagnose its term-validation failure with preserved diagnostics, evaluate instruction/schema alignment without relaxing query safety, and compare on a larger held-out profile/title set with human relevance judgments and bounded real-source samples. Keep this pilot's rejected attempt and all charges in that comparison. No production model switch is implemented by this evaluation.
