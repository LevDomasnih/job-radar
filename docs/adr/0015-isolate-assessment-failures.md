# 0015: Isolate assessment failures within a batch

Status: Accepted

Date: 2026-11-09

## Context

All evaluator errors previously stopped a run. One malformed answer could therefore prevent other vacancies from being evaluated. Continuing indiscriminately would multiply charges when an API key, credit balance, model route or service is unavailable.

## Decision

Use `JobAssessmentError`, a subtype of `ProviderError`, only for a vacancy's unusable assessment/input: oversized local context, malformed Jev answers, invalid text JSON/schema, duplicate criteria, model refusal or output truncation. Record the safe error in that run's pending vacancy snapshot, increment failed, retain available preliminary screening and continue to the next distinct vacancy. Never retry the failed vacancy automatically in the same run. A successful assessment resets the consecutive-error count; three consecutive job errors stop the batch to limit spending on a systematically incompatible route.

Keep other `ProviderError` failures systemic and stop immediately: missing credentials, HTTP errors (including authentication, credit, configuration, rate limiting and service failures), network failures and unusable provider envelopes/accounting. Validate provider response envelopes separately from model-generated assessment content. Missing/empty choices, invalid messages or missing Jev answer objects are systemic failures. Check OpenRouter error envelopes even on HTTP 200, including errors inside a choice or `finish_reason=error`. Optional null error fields are not failures. Never echo provider bodies or error messages. Preserve any valid reported charge independently of token-counter availability, including non-200 responses with accounting metadata. Token counters must fit SQLite's signed 64-bit range. Mark missing/invalid counters as partial usage without replacing the charge with its reservation; reject unusable cost metadata safely; otherwise retain the reservation when usage/billing is uncertain.

A run containing any failed assessment remains partial, even when later jobs succeed. Failed jobs remain pending and never become successful or excluded because of an error. Existing per-run/monthly reservations, maximum job attempts, cancellation, tenant boundaries and delivery rules continue to apply. A later explicit evaluation can reuse accepted Jev screening and attempt the text stage again. Run results show safe per-vacancy errors; previous snapshots are unchanged.

No database migration, new model fallback or evaluator-version bump is needed: the error field is optional snapshot JSON, and accepted assessment semantics/prompts/cache inputs are unchanged.

## Consequences

Individual content failures no longer block otherwise valid work. Outages and repeatedly incompatible responses still stop spending. More distinct jobs can be billed in a partially successful run than before, within the user's existing limits. A partial result may include completed assessments, failed assessments and work not attempted because of limits or a circuit break. Users can inspect failures before explicitly retrying.

See [0012: verified assessments](0012-verified-assessments-and-stage-caches.md), [dashboard processing](../user-guide.md) and the [OpenRouter error reference](https://openrouter.ai/docs/api_reference/errors-and-debugging). The provider can return error bodies with HTTP 200; the transport status alone is insufficient to classify success.
