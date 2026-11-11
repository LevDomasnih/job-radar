# 0020: Separate company discovery from evidence extraction

- Status: Accepted
- Date: 2026-11-11
- Supersedes the combined search/extraction contract and two-request limit in [0017](0017-company-product-evidence-library.md) and [0018](0018-employer-review-and-pay-sources.md). Extends [0019](0019-provider-contracts-and-private-diagnostics.md); ownership, transport and evidence restrictions remain in force.

## Context

Two Vivavis live attempts accepted no facts. The instrumented attempt reached the provider and returned search citations but failed the requested response schema. Mocked safety tests established rejection/accounting behavior, not live retrieval coverage. A single invalid product also discarded independent official facts, while a model could declare missing results without a confirmed search.

## Decision

Separate each research scope into discovery and extraction. An action makes at most four requests and two searches: official discovery, official extraction, optional combined review/pay discovery and extraction. There are no paid retries inside an action. All stages remain inside existing live research/overall budgets; do not increase account budgets on upgrade. Search remains OpenRouter-managed Exa, one use/tool step, six results and 2,000 characters/result per scope. The official query explicitly targets company, product and learning/career pages. No VM crawler or extra provider credential is introduced.

Discovery has no structured-output requirement. Its prose is ignored. Require exactly one reported search before accepting a bounded empty result. Filter allowed public citation URLs, bounded titles/content and conflicting duplicates before extraction. Review discovery excludes clearly unrelated employer profiles. Empty confirmed searches complete normally without an extraction bill. Missing search execution, invalid envelopes and conflicting/malformed citations are failures rather than negative company facts.

Migration 011 stores unverified excerpts separately in an account/company/scope cache, keyed by public company name, captured website, search configuration/source selection and discovery version, expiring after one day. They are private inputs, never shared company facts or another account's evaluation context. Explicit retry after failure may reuse them and pay only for extraction. It never automatically replays interrupted/failed paid work. A changed identity, source selection, account or expiry requires discovery again. Validated public evidence and seven-day missing-result checks remain independently reusable across accounts.

Extraction has no tools. Its provenance comes only from the captured search-service excerpts, never extraction-generated annotations. Use a compact official schema (identity, website, up to six short fact quotes and two named products); restrict website/source URLs to excerpt origins/URLs. Keep full typed observations in storage and derive exact employee counts only from complete recognized source clauses. Product category headings alone are insufficient. Reject source quotes spanning highlight ellipses and incomplete list prefixes. Unknown numeric metadata remains null. A plausible same brand on competing domains needs identity confirmation.

Validate company identity and response envelope before publishing anything. After that, reject individual unsupported facts/products while preserving independently valid items. Report partial acceptance and require explicit retry. Keep complete review/pay context and existing conservative employer/sample/scope gates; a known profile with unusable metrics is now explicitly **Profile found; insufficient evidence**. Never fabricate ratings, infer poor workplace quality from missing reviews or treat official marketing as independent employee experience.

Recheck account/run, captured identity and automatic-research authorization before each paid stage and under publication/cache writes. Recheck enabled review sources before extraction and publication. Known charges and uncertain reservations survive every failure. Diagnostic fields add discovery/extraction stage, cache reuse, schema hash and sanitized schema paths/error types; never record raw answers, arbitrary exception text, prompts or credentials.

## Consequences

Tool-free extraction adds a small possible model charge while search counts stay bounded. Budget exhaustion can leave independently published facts available; it never authorizes spending more. Discovery highlights still limit coverage, review parsers remain conservative and schema support depends on the actual provider route. Passing mocked tests is not measured research accuracy. Keep automatic research disabled by default, publish small live-pilot results with failures/costs and use frozen public excerpt fixtures for offline regression. Human confirmation is still needed for ambiguous identities and workplace judgments.
