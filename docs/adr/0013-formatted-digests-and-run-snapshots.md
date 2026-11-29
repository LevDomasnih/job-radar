# 0013: Formatted Telegram digests and durable run results

- Status: Accepted
- Date: 2026-11-09
- Extends [0006](0006-durable-budgeted-ai-and-delivery.md) and [0012](0012-verified-assessments-and-stage-caches.md).

## Context

Plain-text digests cut AI summaries at 140 characters, exposed long source URLs and provided no link to the associated dashboard results. Evaluation origin IDs alone cannot reconstruct a later run: cache hits retain their original evaluation run, and notification-only runs perform no evaluation. Longer messages also need safe, resumable delivery.

## Decision

Render escaped Telegram HTML with score/status labels, titles, company/work mode, complete summaries, key ratings, coverage and named links. Add an Open run results URL button. Omit zero-only activity counters. Keep summaries intact across bounded message pages; prefer sentence/word boundaries, preserve Unicode code points and count visible UTF-16 units conservatively within Telegram's text limit. Bound oversized title/company metadata explicitly with ellipses. Do not add an AI call to format a digest.

Persist account-owned run snapshots separately from evaluation caches. Migration 004 adds `run_results` and a nullable `app_runs.retry_delivery_id`; it does not rewrite historical assessments, settings, users or credentials. Capture considered evaluations, cache hits, pending work and digest selections. Snapshots retain summary, assessment, ranking, overrides and vacancy metadata as seen during that run. Later weights or evaluations do not change them. Older runs without snapshots show an honest empty state.

Expose authenticated `/runs/{id}` pages. Scope both run lookup and snapshots through the authenticated owner. Job links select the page containing the job. Preserve a strictly validated local run destination through sign-in; no access token is embedded in links. The worker uses the configured dashboard origin: production HTTPS in production, the isolated branch's loopback URL in development.

Store all pages in one durable delivery intent and checkpoint each accepted page before continuing. Mark a job notified only after its final page is accepted. Stop on errors; server errors and ambiguous responses are uncertain. Explicit retries target the original delivery, resume from its checkpoint and never create a second digest. Uncertain retries require duplicate acknowledgement. Queued intents interrupted before sending can be resumed explicitly. Keep historical plain-text payloads compatible; do not silently reformat or resend old deliveries.

## Consequences

Digests are readable without losing summary text, and their links identify stable personal run results. Large digests may contain several Telegram messages. Checkpoints reduce duplicate delivery but cannot guarantee exactly once when a request succeeds remotely before its local checkpoint is saved. Run snapshots increase storage; cached AI work still incurs no new provider cost. Development links remain private and refer to development data, rather than incorrectly pointing at production. Existing messages are unchanged.
