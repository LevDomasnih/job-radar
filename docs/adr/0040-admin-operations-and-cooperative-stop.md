# 0040: Administrator operations and cooperative cancellation

Status: Accepted

Date: 2026-11-13

## Context

Account administration supported admission/revocation but no per-user operational overview or independent automation controls. Revocation blocked new paid work, while collection could continue across segments/retries before checking account state. Operators need bounded controls and aggregate usage without access to another user's private workspace.

## Decision

Add **Administration → Operations** at `/admin?view=operations`. Show per-user and filtered-total pipeline executions/outcomes, other task counts, evaluation counts, reported AI charges, separate unconfirmed reservations, reported token counts, schedule state and current run metadata. Offer 7/30/90-day and all-time windows, email search and 25-account pagination. Outcomes count full `pipeline` runs; AI cost/tokens include all usage in the selected window. Active work/schedule state is current, independent of the reporting window. Aggregate runs and usage before joining to prevent cost/count multiplication. Do not project credentials, model names, prompts, job details, settings, source text, raw errors or assessment content. Existing owner-only workspace routes remain unchanged.

Migration 024 adds default-off `admin_paused` to the durable schedule and an append-only `admin_operation_events` table. Preserve existing schedule fields/history, settings, ciphertext and master keys. Operational aggregates are the explicit administrator exception to the account-owned runs/usage invariant; this grants no access to private run result pages.

**Pause schedule** sets an independent administrator hold and cancels a queued last scheduled run. Preserve the user's automatic/manual choice and interval. User saves cannot clear this hold; manual runs remain allowed while access is active. Releasing the hold restarts an enabled schedule one full interval ahead; a manual-only account stays manual-only. Inactive/unapproved accounts cannot be resumed. Users see a concise administrator-pause notice.

**Cancel run** checks the target owner and exact queued/running state. Queued work becomes cancelled immediately; running work becomes cancel_requested. Account disabling revokes sessions, cancels queued mail/work, requests cancellation of running work and adds an administrator schedule hold in one transaction. Reenabling access does not release that hold. All controls require current administrator authorization, CSRF, allowed origin and recent authentication. Stale actions return a refreshed Operations view without replaying a mutation. Record actor/target/action/run/time with the mutation; never log private payloads. Keep search/window context after actions.

Pass an optional read-only cancellation callback through the existing pipeline, public API client and ingestion. Check admission/run state before work, between collection pages/queries/segments and before evaluation/cache processing. Interrupt pacing and public API retry waits in quarter-second slices when a callback is present. Keep completed page transactions, assessments, known charges and uncertain reservations. A cancellation is not an API failure or an automatic retry. The CLI's default client behavior remains unchanged without a callback. Paid reservations recheck approval and active run state under their existing transaction.

## Consequences

No additional service, environment key, AI request or frontend dependency is required. The Operations view reuses progressive navigation and current-view live refresh. Statistics read existing history and never initiate processing. Pauses and cancellation requests survive restarts. An already running synchronous HTTP/AI request may finish; cancellation cannot retract a provider request or guarantee an immediate stop. Releasing a schedule pause does not replay missed intervals or enable user scheduling implicitly.

See [operator usage](../operations.md), [scheduling](../user-guide.md) and [verification](../../reports/admin-operations-verification-2026-11-13.md).
