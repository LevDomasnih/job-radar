# 0103: Confirmed OpenRouter 402 classification, allowlisted diagnostics, bounded in-flight retry, and budget-only 402 emails

- Status: Accepted
- Date: 2026-11-22

## Context

Previously, `run_alerts.openrouter_failure()` treated any HTTP `402` response whose `error.metadata.limit_source` was not `openrouter_key_limit` or `openrouter_in_flight_budget` as `openrouter_credit` (*"OpenRouter cannot fund this request"*), marked the saved OpenRouter key as `Insufficient credit` in Connections, and queued a failure alert email for **every** `402` failure code — including transient `openrouter_in_flight_budget` holds and bare/unconfirmed `402` blips where the user still had budget. In addition, `provider_diagnostics` did not record which OpenRouter `limit_source` or `reason` triggered a `402`, and `Evaluator.request()` aborted immediately on a pre-flight `openrouter_in_flight_budget` rejection without retrying after `Retry-After`.

## Decision

1. **Allowlisted 402 diagnostics**:
   - Extend `Diagnostic` and `provider_protocol.metadata()` with fixed allowlisted `limit_source` (`openrouter_credits`, `openrouter_key_limit`, `openrouter_in_flight_budget`, `openrouter_guardrail_budget`, `openrouter_workspace_budget`, `byok`, `other`) and `error_reason` (`in_flight_budget_exhausted`, `insufficient_credits`, `weight_exceeds_budget`, `key_limit_exceeded`, `other`) fields, never storing raw provider strings or secrets.
   - Display human-readable limit source and reason labels in `run_detail.html`.
2. **Distinguish confirmed budget exhaustion from transient or unconfirmed 402s**:
   - `openrouter_credit`: only when `402` explicitly reports `limit_source == 'openrouter_credits'` or `reason in {'insufficient_credits', 'weight_exceeds_budget'}`.
   - `openrouter_limit`: when `402`/`403` reports `limit_source in {'openrouter_key_limit', 'openrouter_guardrail_budget', 'openrouter_workspace_budget'}` or `reason == 'key_limit_exceeded'`.
   - `openrouter_busy`: when `402` reports `limit_source == 'openrouter_in_flight_budget'` or `reason == 'in_flight_budget_exhausted'`.
   - `openrouter_payment_rejected`: any other `402` without confirmed budget-exhaustion metadata; does **not** mark the saved key as `Insufficient credit`.
3. **Bounded single pre-flight retry for `openrouter_in_flight_budget`**:
   - When `Evaluator.request()` receives HTTP `402` classified as `openrouter_busy` with **no billable `usage`** (strictly pre-flight rejection before generation), wait `min(Retry-After or 2s, 15s)` within the run deadline (respecting cooperative cancellation) and retry **once** reusing the same reserved ledger/attempt row. Never retry when `usage` was reported or on any other `402`.
4. **Email only on confirmed exhausted budget (not transient/unconfirmed 402s)**:
   - Add `run_alerts.should_email(code)` suppressing failure alert emails for `openrouter_busy` and `openrouter_payment_rejected` in `email_digests.enqueue()`. Partial runs with qualifying matches still deliver their normal match digest without a false failure warning.

## Consequences

- Transient OpenRouter in-flight holds recover cleanly without failing the run, poisoning key status, blocking the vacancy as `billing_uncertain`, or sending false-alarm emails.
- Unconfirmed HTTP 402 responses remain visible in Run details and Overview with allowlisted diagnostics, without sending misleading out-of-budget emails.
- True account credit or key/workspace limit exhaustion (`openrouter_credit` / `openrouter_limit`) continues to mark Connections status and trigger the rolling 7-day failure email alert.
