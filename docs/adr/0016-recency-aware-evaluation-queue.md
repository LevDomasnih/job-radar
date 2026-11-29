# 0016 — Recency-aware evaluation queue

Status: Accepted; shortlist terminology and state deferrals superseded by [0023](0023-application-statuses.md).

Date: 2026-11-09

## Context

Budgeted runs previously processed vacancies by local first discovery, newest first. Importing an old posting could therefore place it ahead of a genuinely new vacancy. Fresh collection could starve the existing backlog, and dismissed/snoozed jobs still consumed evaluation slots.

Posting age is a useful prioritization signal, not proof of availability. [Indeed Hiring Lab](https://hiringlab.indeed.com/indeed-data-faq-2/) explains that postings can remain online after being filled and can represent multiple openings. [Indeed's career guide](https://www.indeed.com/career-advice/finding-a-job/how-long-do-job-postings-stay-up) also describes longer recruitment and cases where applying to older roles is worthwhile. No reliable universal 30/60/90-day closure deadline follows from these sources. The thresholds below are configurable product heuristics, not hiring probabilities.

## Decision

Want to Apply inclusion, age overrides and direct-review exceptions below are superseded by [0087](0087-want-to-apply-ends-ai-review.md). The backlog percentage now applies only to older, unreviewed Inbox jobs.

- A shared offline planner feeds both the estimate and worker. It uses only the current user's matching final/screening caches, deterministic findings and manual corrections. No AI call is made to rank the queue.
- Default fresh window: 14 days. Default automatic age limit: 60 days. Newest postings take 80% of evaluation slots; older/saved jobs receive 20%. Empty lanes lend their capacity to the other lane. Fresh means age at most 14 whole days; automatic deferral begins above 60 whole days.
- Carry the weighted share using the sum of completed evaluations in ended non-targeted evaluation/pipeline runs for that account. With one evaluation per run and both lanes available, the fifth slot goes to older work. Budget-limited runs advance by actual completed evaluations; manual targets and other accounts do not advance this account's share. Failures and cache hits do not advance it.
- Sort fresh jobs by their effective date and stable ID. Sort the backlog by saved status, then a local priority: `(provisional weighted rating or neutral 5 + count of met requirements) × requirement penalty × 2^(-age/30)`. The penalty is 0.25 when a requirement is unmet; otherwise 1. Weights/corrections apply, including when coverage is insufficient to publish a match. This is a queue heuristic with a 30-day half-life, not a hiring-success estimate; it never changes stored assessments or displayed match scores. Unknown fit remains neutral and reviewable.
- Use valid non-future `posted_at`; fall back to `first_seen_at` with an explicit approximate/discovery label. Do not use source creation, material-update or last-seen dates to reset age. Invalid/missing dates do not cause rejection; unknown age enters the backlog.
- Jobs beyond the limit are deferred, preserved and still visible. Saving an older vacancy bypasses the age limit and prioritizes it within the older/saved lane. Dismissed, currently snoozed and source-confirmed closed jobs are deferred even when saved. Only valid `closed_at` at or before the planning time is closure evidence. A direct single-job evaluation bypasses these queue gates within the normal budgets and caches.
- Recheck live shortlist state and age before starting each selected job, so dismissing/snoozing an upcoming vacancy during a run prevents new evaluation work. Settings and source content remain the run's snapshot; an in-flight request cannot be undone.
- New digests skip age/status-deferred vacancies, including previously cached assessments. Saving an old match allows normal digest eligibility again. Historical delivery retries retain their original payload and explicit retry rules.
- Keep eligible pending and deferred counts separate. Only unfinished eligible work causes a job-limit partial run; a run with only deferred jobs completes without paid calls. Run snapshots retain the original age, lane, selected flag and deferral reason. Later settings changes do not rewrite them.
- Queue controls live in Connections & budget. The age limit also sets `open_within_days` for dashboard collection; CLI configuration retains its existing behavior. Collection remains bounded and upstream sorts by source discovery, so queue priority cannot guarantee discovery of every recent posting. Saved roles already in storage remain available beyond the collection window.
- Queue controls are operational settings, excluded from both semantic cache keys. Existing settings and queued snapshots receive defaults through validation; no database migration or paid replay is required.

## Consequences

AI budget prioritizes timely opportunities while preserving room for older interesting roles. Users may choose 30 days for a tighter search or 90 for a broader backlog without changing evaluations. The 20% share is capacity across successful evaluations, not a spending promise or strict wall-clock fairness guarantee; failures, no available work and saved candidates affect which jobs progress. Saving many roles can delay unsaved backlog roles. Availability remains uncertain unless the source reports closure; source refresh/probing and scheduling are separate future work.
