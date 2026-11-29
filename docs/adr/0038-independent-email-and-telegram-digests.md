# 0038: Independent email and Telegram digests

Status: Accepted; shared quiet-message behavior superseded by [0039](0039-scheduled-pipelines-and-email-opt-out.md)

Date: 2026-11-13

## Context

Users could retain results in the dashboard and optionally receive Telegram digests. Registration/approval already used an operator-owned SMTP service, but vacancy notifications had no email channel. Users need email, Telegram, both or neither without supplying another provider credential.

## Decision

Add opt-in `email_enabled`, defaulting to false for new and historical settings. Email goes only to the current verified sign-in address of an active, approved account. No alternative address, Gmail scope, user SMTP credential or new environment secret is introduced. The operator's existing SMTP configuration remains worker-only.

Put channel switches and common match/item/review/quiet filters in **Connections & budget → Notifications**. Telegram holds bot linking, private commands and optional group IDs. Preserve section-save isolation and legacy Telegram form submissions. Linking a bot preserves the user's automatic-delivery choice. A private `/run` still requests its explicit Telegram completion reply; its forced quiet reply does not override the ordinary email quiet preference.

Migration 022 adds `email_deliveries`, `email_notified_jobs` and an owner/run index. It does not rewrite settings, old deliveries, notified jobs, run snapshots, credentials or keys, and queues no mail. Evaluation cache inputs are unchanged. Save the email intent and run completion in one transaction; a failed intent rolls back to a savepoint while retaining evaluations and a visible safe error.

Use the existing independent single mail thread. Verification and approval mail receive a turn before digest mail. Each email has a fixed recipient, immutable selected job summaries and stable Message-ID. Recheck activation, approval, ownership proof, current address and email opt-in before claiming. Opt-out or disabling cancels queued email. A send already in progress cannot be recalled.

Keep channel deduplication independent. Email reserves matching material versions while queued/sending/uncertain, then records accepted material signatures with their highest accepted scores. A Telegram send cannot suppress email; an older email retry cannot erase a newer material version's deduplication. Explicit retries reuse the original payload without reevaluation. Known temporary SMTP failures receive at most three attempts with backoff. Lost DATA acknowledgements, restart during sending and failed acceptance checkpoints become uncertain and require duplicate acknowledgement. Provider acceptance is distinct from inbox arrival.

Allow at most 24 newly attempted digest intents per account in a rolling day; excess remains queued with a visible reason. Explicit retries are limited to five requests per account per 15 minutes. These bounds do not delay account verification/approval. No scheduled collection, extra AI call or automatic replay of uncertain messages is added.

Render multipart plain text and responsive HTML with a monochrome header, clear score/review accents, complete summaries, separate bonus/equity flags, evidence coverage, review checks and protected run/assessment links. Escape source/model text and allow only HTTP(S) original links. No remote images, tracking, external fonts or bearer access links. Delivery history and asynchronous state updates appear on Runs and run results.

## Consequences

Users can configure automatic delivery independently of their AI and bot credentials. The website remains the durable source of results when channels are off or unavailable. Shared SMTP failure is visible as queued/failed/unknown delivery without rerunning evaluations or preventing Telegram delivery. Email cannot guarantee inbox placement or exactly-once transport; the outbox makes uncertainty explicit.

See [notification usage](../notifications.md), [email operations](../installation.md), [verification](../../reports/email-digests-verification-2026-11-13.md) and [synthetic email preview](../../tests/fixtures/email-digest-preview.html).
