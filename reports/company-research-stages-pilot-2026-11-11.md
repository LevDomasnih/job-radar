# Staged company research: engineering pilot

Date: 2026-11-10–11. Model: `openai/gpt-6-luna` through the existing development OpenRouter credential. Isolated development stack on loopback 8814; automatic research and Telegram commands/delivery disabled. This is an iterative development sample, not a held-out accuracy benchmark. [Machine-readable results](company-research-stages-pilot-2026-11-11.json).

## Observations

| Company / checkpoint | Accepted facts / products | Outcome |
| --- | --- | --- |
| VIVAVIS AG, final clause/context check | 3 / 0 | Useful official evidence retained; unsupported optional items rejected independently. |
| Grafana Labs, earlier checkpoint | 2 / 1 | Official company context and Grafana Cloud brief retained; rejected optional items do not discard them. |
| Plausible Analytics | 3 / 0 | Official evidence accepted; all three review/pay lookups completed with no usable results. |
| Modal Labs, unconfirmed identity | 0 / 0 | Excerpts used the brand Modal without establishing the full employer name. Identity remains ambiguous; no facts published. |
| Modal Labs, confirmed development-only domain | 2 / 0 | Official facts accepted after supplying the checked domain; rejected optional items remain unaccepted. |

Partial means some requested evidence needs review, not that all company information was lost. No usable workplace ratings were accepted in this sample. Bounded misses do not establish that a profile does not exist and never reduce a company score. Numeric workplace facts, product interest and career quality remain unknown without suitable evidence.

The first draft exposed two additional failures: Plausible exhausted the original extraction output limit, and Modal failed employer identity/provenance validation. The compact official schema now separates facts from review metadata, restricts origin/source URLs to discovery results and reports name uncertainty explicitly. Plausible's successful retry reused its original excerpts without another official-site search. Reuse was also observed on explicit Vivavis and Modal extraction retries.

Three generic product headings and two incomplete facts accepted by earlier drafts were archived in this development database, preserving history. The final validator rejects product-name-only descriptions, list prefixes and quotes spanning highlight ellipses. These are development corrections, not evidence of perfect factual accuracy.

## Cost and limits

Across **32 provider-request attempts**, known charges total **USD 0.11491059**. The last extraction returned **HTTP 402** without reported cost; its **USD 0.0068106** reservation remains held. Total application-accounted usage is **USD 0.12172119**, below the **USD 0.15** cap. Live calls stopped at that rejection. Existing development-bot and production settings, credentials and data were not changed by the pilot. These mixed cached/fresh attempts are not a per-company cost forecast.

The sample yielded official information for three companies without manual domain confirmation; a fourth succeeded after confirmed identity input. Cases were reused while fixing code, so these outcomes are not an independent success-rate estimate. Search snippets can omit relevant legal names, product names or complete source sentences. The initial English-oriented review parsers and the combined review-site query still limit coverage. Expanding multilingual source coverage and obtaining independent human reference judgments remain separate quality work.

## Reproducibility

[Frozen public excerpt cases](https://github.com/ValeriiZhyla/job-radar/blob/41548b7c4763717730f01405e35474ac9b2731ec/tests/fixtures/company_research_excerpt_cases.json) cover Vivavis's incomplete learning highlight, Grafana's product context, Plausible's company description and Modal's brand-versus-employer identity with/without a confirmed domain. Offline stage tests additionally cover evidenced empty searches, missing search counts, budget/cancellation between stages, cache tenant/identity/expiry boundaries, conflicting oversized duplicates and competing brand domains. They make no real provider calls.

Reference pages checked during this pilot: [VIVAVIS overview](https://www.vivavis.com/en/about/vivavis-at-a-glance/), [learning](https://www.vivavis.com/en/career/learning-and-developement/), [Grafana Labs](https://grafana.com/about/grafana-labs/), [Plausible](https://plausible.io/about), and [Modal's company/legal notice](https://modal.com/company). The references and semantic checks were prepared by Codex, not an independent human reviewer.

An independent offline review reproduced negation loss in selected quote fragments and false negative caching when an unrelated hit masked a malformed target. Both were corrected: complete clauses and bounded source context preserve meaning; source-specific discovery issues cannot become cached misses, while independent valid evidence survives. A final live Vivavis action accepted three facts under these checks. Partial still records rejected optional evidence.

The final product-context validation attempt reached discovery, then OpenRouter rejected extraction with HTTP 402. It supplies no new product result. Product title/paragraph qualifiers, typed context serialization, legacy refresh behavior and migration preservation are verified using offline regression cases. Earlier successful checkpoints remain development evidence; they do not establish a successful live extraction under the final product-context checks. An explicitly requested retry needs sufficient provider credit/key allowance.
