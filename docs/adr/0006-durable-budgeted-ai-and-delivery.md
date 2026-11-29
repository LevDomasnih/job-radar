# 0006: Durable, budgeted evaluation and delivery

- Status: AI-provider selection superseded by [0011](0011-openrouter-only.md); other decisions remain accepted.
- The unchanged-screening-summary policy is superseded by [0012](0012-verified-assessments-and-stage-caches.md).
- Recorded: 2026-11-08
- Supersedes the AI deferral in [0004](0004-quality-evaluation-before-ai.md); its quality requirements remain applicable.

## Context

AI evaluation and Telegram delivery add paid and external side effects. Preferences change frequently, unknown information is common, and a failed request may already have consumed credit or delivered a message.

## Decision

Use a durable SQLite run queue and one worker process protected by an exclusive file lock. Runs snapshot user settings, report progress and preserve partial assessments. After a worker restart, mark active runs interrupted and sending messages uncertain; do not replay them automatically.

Support rules, Jev rubric evaluation, and Gemini structured assessment. Jev can select source-passage identifiers and return typed scores; Gemini can generate a brief without changing Jev results. Validate schemas, configured answer values and source references. Unknowns remain unknown. Strong deterministic exclusions cannot be cancelled by a model answer. Leave automatic exclusion disabled until the user validates quality.

Cache assessments by user, material vacancy content, semantic profile/rubrics, company sources, evaluator/rule versions and models. Weights, thresholds and budget settings are outside the semantic key. Changing weights recalculates ranking locally. Preserve screened Jev output if summary generation fails, and keep prior semantic versions and configuration snapshots. Manual corrections remain separate.

Before an AI call, atomically reserve a conservative estimated cost against the account's run/month allowances. Settle against reported token usage, including thinking output. Ambiguous responses retain their reservation. Stop on provider/configuration failure and leave work pending; paid requests have no automatic retry. Rates are estimates and app allowances do not enforce the vendor's billing.

Persist delivery intent and status before Telegram calls. Deduplicate previously announced jobs by material content and significant match improvement. Only mark jobs notified after confirmed success. Expose failed/uncertain deliveries and require acknowledgement before retrying a possibly delivered message.

## Consequences

Reprocessing is inexpensive and inspectable. Paid usage and messaging are recoverable without assuming exactly-once external side effects. One worker limits throughput and avoids distributed locking; higher-volume deployments can replace the queue while retaining tenant-scoped assessment and ledger contracts. Live provider quality remains unverified until credentials and fresh reviewed labels are supplied; mocked adapter tests establish behavior, not ranking accuracy.
