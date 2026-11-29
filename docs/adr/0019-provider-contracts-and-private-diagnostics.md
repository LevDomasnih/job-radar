# 0019 — Provider contracts and private diagnostics

Company research behavior is superseded by [0021](0021-retire-automatic-company-research.md). Transport, accounting and historical diagnostic guarantees remain active.
- Status: Accepted
- Date: 2026-11-10
- Extends [0015](0015-isolate-assessment-failures.md) and partially supersedes [0018](0018-employer-review-and-pay-sources.md): empty source-list handling and provider response diagnostics. Evidence, ownership and budget policies remain in force.

## Context

A user-authorized live VIVAVIS AG pilot made two charged requests but accepted no evidence. The official response failed validation and the review response was unusable. Only safe generic errors were retained, so their exact causes cannot be reconstructed. This does not establish missing profiles or prove which provider behavior failed.

Inspection found a separate reproducible contract mismatch: the requested review schema permits an empty source list, but the adapter classified every omitted source as invalid even when the entire list was empty. Missing website data is expected; malformed provider output is a different outcome. Mocked success cases and code review do not prove live compatibility.

## Decision

Keep one fixed OpenRouter origin, existing per-account credentials and model allowlists. Preserve existing connect/read timeouts, monetary reservations and no automatic paid retries. Request identity encoding and cap both wire and decoded responses at 2 MiB. Gzip/deflate use an output-limited decoder before allocating expanded chunks; reject unsupported, truncated or trailing encoded streams. Normalize optional Retry-After seconds/date metadata and ignore malformed values before accounting; close the response on completion or failure and refuse redirects even if a supplied client enables them. Strictly decode UTF-8 and parse complete JSON objects with at most 64 levels. Accept a standalone JSON Markdown fence without repairing claims or discarding surrounding prose. Reject duplicate keys, non-finite numbers, malformed JSON, oversized responses and unsupported envelopes. No untrusted tool calls are executed locally.

Distinguish three boundaries:

- Transport/provider/response-contract failure: keep known charges or the uncertain reservation, record a private diagnostic and stop further paid stages on that route. An official response refusal, incomplete answer, malformed JSON or schema failure stops the additional review request. Source-quote rejection may still leave independent review sources usable.
- Valid missing data: explicit not_found/unavailable and a valid, wholly empty review source list complete normally, publish no facts and reuse the existing seven-day negative cache. A partially populated list that omits one requested source remains an invalid response for that source; independently valid sources survive.
- Evidence rejection: preserve identity, quote, native scale, scope and complete-context checks. Do not convert malformed output or unproven claims into a successful missing-profile claim. Do not infer zero ratings, a low match or a closed vacancy from absent data.

Migration 010 adds diagnostics_json to the existing account-owned usage ledger, defaulting historical rows to an empty object. It does not rewrite billing, credentials or research history. Diagnostics use fixed scopes/codes, bounded counts, HTTP status, completion reason, reported search count, schema-owned field names and a restricted provider generation reference. Never persist response bodies, source excerpts, prompts, arbitrary error text, unknown JSON keys, headers or authentication values there. Source issues retain only fixed source names/codes. Reads and writes require the ledger owner and run. The run page shows the last 100 request diagnostics under Connection details; the financial status and confirmed/reserved amount remain separate from evidence acceptance.

Evaluator 3.2/screening 2.2 reflect stricter provider JSON validation. Historical snapshots remain readable; caches become stale without starting paid work. No model fallback, provider alternative, credential change, new search request or budget increase is introduced.

## Consequences

No-data outcomes have deterministic successful behavior, and future rejected responses can be investigated without retaining sensitive upstream text. A provider outage or invalid contract cannot become a fabricated source miss or an unbounded paid retry loop. Retained reservations remain estimates when the provider cannot confirm a cost.

This does not guarantee external availability, valid model output, source truth or search coverage. Per-read timeouts are not an absolute request wall-clock deadline. Older failed responses cannot be recovered from these diagnostics. A fresh live pilot must be explicitly authorized; this implementation is validated with mocked failures and synthetic persistence tests, not additional paid requests.

References: [OpenRouter server tools](https://openrouter.ai/docs/guides/features/server-tools), [structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs), [API error handling](https://openrouter.ai/docs/api/reference/errors-and-debugging).
