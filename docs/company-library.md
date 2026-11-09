# Company and product library

Open **Company library** in the dashboard. Companies are seeded from the collected vacancy pool, with your saved/highly rated opportunities first. Profiles show compact product descriptions and labels, dated company facts, original workplace metrics and source links. This is a growing library, not a preloaded commercial employer dataset.

## Start using it

1. Open a company and choose **Research / refresh**. It uses your OpenRouter credential and current research model/limits. Recent successful research is reused without another call; ambiguous, failed or interrupted attempts appear in your private history. The action goes through the same durable worker as job evaluation.
2. Add private observations for metrics you have checked: Kununu/Glassdoor overall and category ratings, review counts, recommendation rates, headcount, engineering practices, learning frameworks or business events. Preserve original units, scope and data date. Workplace stars stay on 1–5; recommendation percentages stay on 0–100. Missing is unknown, not zero. External access/reuse permissions remain source-specific; this feature does not scrape restricted review sites.
3. Add short product descriptions and comma-separated labels. Saving the same product name updates its version; privately associated vacancies follow the current version. Products are kept separate from the company's general description.
4. On a vacancy, select its actual employer and product when known. This mapping is private and can be reset to the source employer. A recruiter's brand is not evidence about its unnamed client. Do not assume every role at a multi-product employer serves the same product.
5. Under **Connections & budget → Company research**, enable automatic enrichment if desired. It runs after preliminary screening for selected promising jobs, before final verification, at most once per company in that run. Defaults: automatic enrichment off, two companies/run, $0.05 research/run, $0.50 research/month and 90 days between needed research. It also counts against overall run/monthly limits. Research settings are separate from the vacancy text model and both semantic cache keys.

Automatic research can establish what a company builds and what its official site claims about size, engineering and career frameworks. It does not turn company marketing into verified employee experience or infer prestige from a familiar brand. Workplace reputation remains unknown where appropriate sources are missing. Search is provided through OpenRouter, using the same account key; no additional search-provider credential is needed.

## What is shared

Source employer names, public researched facts and public products can be reused across accounts. The research request contains only a public company name/known website, a fixed task and date; it never includes your profile, shortlist, private evidence or preferences.

Manual observations/products, legacy evidence notes, vacancy associations, assessments, corrections, research history and bills are private. A shared profile may therefore show different private overlays to different users. Administrators can confirm the official website, map existing source-name variants and record a parent relationship; they cannot read another user's private evidence. Alias changes preserve source rows and can be reversed. Parent facts are never inherited by a subsidiary.

## Freshness, history and assessments

Every observation preserves its source, observation date, optional factual date, original value/scale, review count and scope. Employee counts are labeled source claims; one observation never establishes growth. Historical values remain available after replacement or archival. Retired and stale observations do not silently become evidence of a negative finding.

Research facts expire after 180 days for product/general/engineering information, 90 days for headcount and 30 days for business events. Private observations default to 90 days with a configurable 7–365-day interval. Expired facts remain visible or historical but are not supplied to AI. A missing field on refresh is unknown, not proof that the company/product has changed. Refresh is on demand or during an enabled pipeline, not scheduled crawling.

New or changed evidence makes affected job assessments stale; a later evaluation respects the normal queue and budgets. Final verification in the same run receives facts collected earlier in that run. Unchanged timely refreshes extend expiry without replacing fact IDs or invalidating assessments. Weight-only changes are still free, and old run snapshots remain unchanged. Evaluator v3/screening v2 mark older results stale without starting paid work.

A failed research stage does not prevent the vacancy assessment: company dimensions can remain unknown. Runs display research progress and owned attempt details; pipeline digests/history include research counters. Standalone company research does not send a job digest. Interrupted or failed research is not automatically replayed, even when another pipeline starts. Explicit retry can incur another charge.

## Verification boundary

The adapter uses OpenRouter's documented `openrouter:web_search` server tool with Exa pinned, one tool step/use, three results and 2,000 characters per result. Public fact text and product descriptions must be short contiguous extracts from returned source content, in its original language. Product descriptions must include the product name. Labels are explicitly inferred classifications with source-keyword checks. Scope and dates need support in the selected extract. Structured counts accept only a small complete affirmative grammar (for example, “Company has N employees worldwide”). Validation and stored evidence use the surrounding source clause, so a selected fragment cannot hide a qualifier. Bounds, ranges, decimal/ambiguous separators and approximate counts retain the extract with a null value under employee range; other numeric facts remain within their source quote. It rejects generated-only URLs, unsupported claims, restricted sources and ambiguous identity. This is provenance and bounded extraction, not independent fact verification. AI-matched identity is labeled separately from administrator-confirmed identity. Publication rechecks account/run authorization, the automatic toggle and the captured website under a write transaction; corrected identity or disabled automatic work discards the result while preserving its charge.

Search and model charges share atomic reservations. When the provider does not report total cost, the conservative reservation remains held even if token counts exist, because search charges cannot be reconstructed from tokens alone. The offline job estimate explicitly excludes the optional company research allowance. No API-billed requests are used for routine tests; provider/schema/model compatibility still requires an explicitly authorized live pilot.

See [0017](0017-company-product-evidence-library.md) for architecture and [OpenRouter server search documentation](https://openrouter.ai/docs/guides/features/server-tools/web-search) for the upstream interface.
