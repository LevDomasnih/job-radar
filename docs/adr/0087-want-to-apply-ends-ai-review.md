# 0087: Want to Apply ends AI review

Status: Accepted  
Date: 2026-11-19

## Context

The evaluation queue reserved a share for both older jobs and Want to Apply jobs. Saving a job bypassed the age limit and prioritized it for review whenever it lacked a current complete assessment. That spent review capacity on a decision the owner had already made and made the percentage difficult to explain.

## Decision

The stop rule extends to Ignored and all current Tracking stages/outcomes under [0088](0088-all-personal-decisions-stop-review.md), including direct retries and paid-reservation checks.

Want to Apply is the owner's decision to pursue a job. Exclude those positions from routine review, pending-review estimates and new match digests. Remove Evaluate/Retry actions and pending/refresh prompts for them. Reject new targeted evaluation/retry submissions for that owner's decided job. Recheck live state for previously queued work and before a separate paid brief following screening. A request already in flight can finish; retain its result and charges and skip subsequent review stages. These skips are ordinary deferrals, not run failures or paid retries.

The percentage reserves evaluation slots for older, unreviewed Inbox jobs only. Preserve the saved percentage, default 20%, freshness/age bounds, carried shares across completed reviews and borrowing unused capacity. Remove saved-job age overrides and backlog priority. Ordinary direct review for other states retains existing rules and limits. An owner can explicitly change their personal decision back to New; no state is changed implicitly.

Preserve notes, application decisions, assessments, cache keys, paid attempts, uncertain holds, owner isolation and all historical run/delivery payloads. Previously queued delivery retries keep their original content and consent rules. No migration, source-query change, provider expansion or implicit work is introduced.

This supersedes Want to Apply inclusion/age overrides and its direct-review exception in [0016](0016-recency-aware-evaluation-queue.md) and [0023](0023-application-statuses.md). Historical lane labels remain readable.

## Verification

Cover current/missing results, fresh and old saved jobs, owner isolation, percentage extremes, estimates and carried shares, stale form/retry rejection, pre-existing targeted runs, decisions during a run or screening, retained screening costs, digest exclusion, notes/history preservation and desktop/mobile application actions.
