# 0039: Scheduled pipelines and mailbox opt-out

Status: Accepted

Date: 2026-11-13

Schedule choice, interval units and the first automatic run are superseded by [0083](0083-explicit-execution-choice-and-setup-ready-start.md). Mail opt-out and delivery guarantees remain unchanged.

## Context

Users need recurring collection/evaluation with their own budgets and job limits. Telegram should report a run even when it finds nothing; email should announce only new qualifying results. Every outgoing email needs a visible unsubscribe action. This supersedes the shared quiet-message preference described in [0038](0038-independent-email-and-telegram-digests.md).

## Decision

Add an opt-in **Connections & budget → Schedule** form for a 1–365 day interval, next UTC run time and last scheduled run. Enabling or changing the interval starts the countdown from saving; saving unchanged settings preserves it. Disabling cancels a queued last scheduled run, while started work can finish. Scheduling uses 24-hour days, not a local calendar time or cron expression.

The existing exclusive worker checks durable `pipeline_schedules` before claiming work. Atomically insert one full-pipeline run with current owner settings and advance its next time from enqueue. Do not overlap another active run for that account, replay missed intervals or retry failed AI work on restart. Delay blocked schedules with fixed visible reasons for inactive/unapproved accounts, incomplete setup, missing AI credentials or an existing run. Normal per-run job caps and live spending reservations still apply. All schedules default off; migration 023 enables nothing and changes no historical data or keys.

Enabled Telegram sends a summary after evaluation/pipeline/digest runs, including quiet and failed runs. Collection-only and cancelled runs retain their existing behavior. Explicit bot replies still work with automatic Telegram off. Email queues only when its independent deduplication and configured filters select at least one new qualifying job. Retain `notify_quiet` only for historical settings compatibility; it no longer controls either channel and is absent from the form. Notification limits affect digest size, not the website's qualifying results.

All verification, approval and digest MIME messages include a styled **Unsubscribe** button and a plain-text link. The worker decorates messages with an encrypted, purpose/account/address-bound opt-out proof using the existing master key. It grants no account access, needs no new secret and is not stored in the delivery payload. Its long-lived authority is limited to stopping email for that exact address. Reusing an old link can opt out again after a later opt-in.

GET validates the proof, transfers it to a 30-minute HttpOnly path-scoped cookie and redirects to a clean URL. It never changes subscription state. Suppress referrers on the proof-bearing response; the clean confirmation page uses same-origin policy so browser form POST retains normal origin validation. POST requires anonymous CSRF plus allowed origin and revalidates the proof. No sign-in is needed, and no account details/proof appear in confirmation HTML.

Confirmation disables job email, records an address-bound suppression for automatic account notices, cancels queued digest/approval mail and invalidates outstanding registration proofs. Preserve Telegram, schedules, AI limits, sessions and history. Already sending mail cannot be recalled. A deliberate new registration request can still send its requested verification email without clearing the automatic-mail suppression. Explicit authenticated email opt-in clears suppression. Unsubscribe is not account deletion or a way to stop another account's mail by supplying its ID.

## Consequences

No scheduler service, cron configuration, provider API, environment credential or AI cache change is required. Schedules and opt-outs survive restarts. External delivery remains best effort: provider acceptance does not prove inbox arrival, and uncertain sends require the existing explicit duplicate acknowledgement. Worker downtime/long work may delay a scheduled run; one overdue run resumes when eligible, without catch-up bursts.

See [scheduling](../user-guide.md), [notifications](../notifications.md) and [verification evidence](../../reports/scheduling-verification-2026-11-13.md).
