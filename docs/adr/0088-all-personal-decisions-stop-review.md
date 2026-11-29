# 0088: All personal decisions stop vacancy review

Status: Accepted  
Date: 2026-11-19

## Context

The audit following [0087](0087-want-to-apply-ends-ai-review.md) found that Ignored and Applied jobs were excluded from routine queues but could still enter direct evaluations/retries. A decision during screening stopped the brief only for Want to Apply. Tracking stages and outcomes share the Applied discovery state, with a separate owner-scoped tracking record.

## Decision

Use one review-stop rule for Want to Apply, Ignored and Applied, and for any owner application record that remains tracked, including closed outcomes. Apply it to queue selection/estimates, direct enqueue/retry admission, the live worker checks before a job and after screening, and the atomic paid reservation for vacancy attempts. A late decision raises an ordinary review-stop signal; the worker records a deferral without failure alerts, new reservation or attempt, or transport call.

Read tracking evidence from the same owner at every layer. Queue planning joins it in one batch; live admission/reservation reads it under the existing transaction. Track-aware UI omits Evaluate/Retry and pending/refresh prompts while retaining original postings, notes, history, scores and application controls. Current tracking is authoritative even if a personal status row is absent or inconsistent; never repair records implicitly. Explicitly returning a job to New and untracking it can restore normal eligibility.

Manual and scheduled pipelines, stored-job runs and Telegram /run use the same worker planner. Profile-to-search generation is a separate explicit workflow without a vacancy attempt and keeps its existing consent/budget rules. A provider request already in flight may finish; retain accepted results and all reported charges/uncertain holds. No paid semantic-key changes, migrations, source expansion, implicit work or historical delivery rewrites are introduced.

This supersedes direct-evaluation bypasses for Ignored/Applied in [0016](0016-recency-aware-evaluation-queue.md), [0023](0023-application-statuses.md) and the limited Want to Apply-only scope of 0087. Age and source-closure bypasses for other explicit Inbox review remain unchanged.

## Verification

Cover every personal decision, all Tracking stages and outcomes, current/missing/stale assessments, owner isolation, existing targeted work, live decisions during screening and reservation, retained charges/history, normal New-job feedback, retry barriers and responsive Tracking/application workflows.
