# 0075: Actionable run failure alerts

- Status: Accepted
- Date: 2026-11-18
- Extends [0038](0038-independent-email-and-telegram-digests.md) and [0039](0039-scheduled-pipelines-and-email-opt-out.md).

## Decision

Use fixed, credential-free failure categories across run errors, Telegram, email and Overview. Distinguish missing/rejected/expired OpenRouter keys, insufficient credit, exhausted key budgets, temporary in-flight spending holds and forbidden requests. Interpret documented numeric codes and allowlisted metadata; only the exact documented expiry message identifies expiry. Do not copy provider messages or remedy hints. Unrecognized authentication failures explain that invalid, disabled or expired keys are possible. Keep usage settlement, persistent attempt barriers, reservations, cancellation and paid request behavior unchanged. No cache-key or prompt changes.

Metadata checks remain explicit, bounded and free of generation/messages. A known expired or exhausted key is visibly marked. Paid requests can mark failures only against the exact credential revision used; replacing/removing a key cannot inherit an old request's status. A successful request clears an obsolete failure badge. Advise a dedicated regular OpenRouter key, a small provider spending cap and an expiry date beside the password input, with a link to key creation. App limits remain estimates, separate from provider limits.

A failed or partially failed evaluation/pipeline (and failed collection) keeps one safe failure code in its run progress. Hide this implementation field from activity counters. Expected app budget/job-limit stops and explicit cancellation do not create failure alerts. Overview shows an actionable banner for the latest completed collection/evaluation/pipeline when it contains a failure; every run retains its error in owner-only history. A later completed run replaces the Overview state without erasing history. Generation errors continue to appear in the generated draft; this change does not send pipeline notifications for generation.

Telegram adds the action to the existing once-per-run digest, including quiet failure runs. Do not add a second failure message/delivery. The existing owner/run delivery intent and page acceptance checkpoints prevent implicit replay, including uncertain outcomes. If Telegram is unavailable, email and website reporting continue; Telegram cannot deliver an alert through an invalid or inaccessible bot. A rejected Telegram token and a forbidden chat have separate fixed messages in email/run details; only a confirmed 401 marks the exact bot-token revision invalid.

Email can contain an actionable failure without matching vacancies. Reuse the existing owner/run-unique outbox and worker mail thread; commit the intent with run completion. Failure mail is globally limited per owner, across causes, keys and recipients, to one outbox message per rolling seven days. Reserve an unsent queued/in-flight alert; persist the last transport-attempt time under the write lock before SMTP. Check the window at enqueue, dispatch and explicit retry. Definite transient SMTP rejection can retry the same intent at most three times; an uncertain send is never replayed automatically. Changing status, settings, key or address cannot reset the window. Suppressed failures remain in Telegram/run history; do not accumulate a delayed message for every failure. Qualifying jobs from suppressed failure runs remain eligible for a later normal digest.

Use existing explicit channel preferences: Telegram requires its enabled/configured destination, and email requires enabled notifications, a verified current sign-in address and no automatic-mail opt-out. Recheck admission/address/preferences before transport, preserve unsubscribe and account erasure. Migration 004 only adds nullable failure metadata and a partial index to `email_deliveries`; it changes no preferences, historical payloads or existing deliveries and enqueues nothing.

## Security findings and limits

Passwords already use Argon2id with independent random 16-byte salts, 64 MiB memory, three iterations and two lanes. No pepper is configured. Login/recovery/verification bearer proofs are hashed rather than stored as reusable plaintext. OpenRouter, Telegram and optional source credentials use authenticated Fernet encryption, bound to owner and purpose, under the persistent private master key.

This protects a database-only disclosure. The same VM holds the decryption key and can use credentials at runtime: a full VM/root compromise, process-memory disclosure, or database-plus-key backup leak can expose them. This change does not claim off-host key isolation or introduce a pepper/KMS without a separate recovery/operations design.

## Validation

Mocked transports cover actionable HTTP and HTTP-200 error envelopes, safe accounting, no extra paid retry, per-run Telegram deduplication, empty-match emails, cross-case rolling bounds/restarts/uncertain sends, current-address/consent/admission rechecks and owner isolation. Browser checks cover native/mobile and enhanced/desktop guidance, semantic error color, links, hidden internal fields and 200% reflow. No real keys, provider generations or outbound messages are used.

Primary provider contracts: [errors](https://openrouter.ai/docs/api-reference/errors-and-debugging), [key and budget limits](https://openrouter.ai/docs/api-reference/limits), [key creation](https://openrouter.ai/docs/api/api-reference/api-keys/create-a-new-api-key).
