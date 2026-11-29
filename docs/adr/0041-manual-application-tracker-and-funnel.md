# 0041: Manual application milestones and cohort insights

Status: Accepted
Date: 2026-11-13

External application entry is added by [0089](0089-manual-applications-and-telegram-track.md), extending this decision's original source-only scope.

## Context

Applied alone cannot explain interview conversion or where a search loses
momentum. Hiring processes vary too much to require a uniform interview-round
workflow. Source vacancy closure and employer promises cannot establish an
application outcome. Existing Applied records have no reliable application date.

## Decision

Extend [0023](0023-application-statuses.md) with an account-owned application
record, observed milestones and a bounded on-screen timeline. Keep discovery
states New, Want to apply, Applied and Ignore. Marking Applied creates tracking
with today's date; existing Applied rows migrate with unknown date/score. No
existing tables, keys, settings, assessments or notification histories change.

Use four broad milestones: Applied, Screening, Interviewing and Offer. Users can
skip stages, backdate known dates or leave them unknown. Closing an application
retains the last stage reached and uses Rejected, Ghosted, Withdrawn, Offer
accepted or Offer declined. Hiring cancelled is an optional rejection reason;
there is no Position closed outcome. Ghosting is always a manual decision.
Reopening preserves milestones and timeline. Accepted/declined offers require
the Offer stage; choosing either in the web form visibly selects that stage.

Milestone updates record a date; correcting an earlier stage removes later
milestones from current insights while retaining timeline history. A closure at
an unrecorded later stage records an unknown milestone date, never the close
date as a fictitious interview date. Validate known dates in stage order and
never put historical events in the future. Dates are calendar dates; quick
actions default to Europe/Berlin's current date. Recorded timestamps remain UTC.

Persist optional next action/follow-up date, timeline notes and a frozen match
score from a current complete assessment at first application. Missing/stale
assessments yield an unknown snapshot. Reweighting/reevaluation never rewrites
the recorded score. Follow-up dates are display-only, without scheduled messages.

The Applications workspace separates Active, Closed and Insights. Active stages
form a responsive board, capped at 12 previews per column with complete paginated
stage lists. Closed lists are paginated. Filters apply to the application-date
cohort, including later outcomes. Unknown application dates participate in All
but are explicitly excluded from date ranges. Funnel thresholds mean "reached
this stage or further"; skipped stages receive no invented meetings or dates.
Current active counts and closing outcomes are separate. Unresolved applications
never become rejections. Interview timing uses only observed application and
interview dates, shows its sample count and excludes missing observations.

All updates are manual and tenant-scoped, authenticated and protected by CSRF
and allowed-origin checks. Serialize writes with IMMEDIATE transactions and an
expected application revision. An old status Undo also checks its application
revision. Changing discovery state away from Applied removes the record from
the tracker/insights but preserves it and its timeline; marking Applied again
restores that same application. One tracked application per account/vacancy is
the MVP scope, not automatic creation of reapplication attempts.

Application changes never submit applications, trigger providers, alter caches,
enqueue runs or send notifications. Tracked jobs keep discovery state Applied
and remain deferred from automatic processing/digests for every stage/outcome.
Source updates cannot advance or close an application. Administrators receive no
new access to private progress, outcomes or notes. Exports include complete
owner-scoped tracking/history; detail pages show at most the latest 100 events.

## Consequences

Users can maintain a meaningful funnel with one-click milestone updates and a
small closing form. The charts describe recorded personal activity, not employer
truth, causal explanations or finalized conversion rates for unresolved cohorts.
Optional notes cover varying interview processes without new status taxonomies.
External applications, separate reapplication attempts, email/calendar ingestion,
automatic ghost detection and follow-up notifications remain outside this change.
