# 0080: Overview workflow sections

- Status: Accepted
- Date: 2026-11-19
- Extends [0077](0077-reusable-guide-and-overview-configuration.md) and [0051](0051-position-activity-and-single-shortlist.md).

Overview checklist columns and the Pipeline & budget status are superseded by [0085](0085-overview-pipeline-readiness.md).

## Context

The Overview repeated AI selections and follow-ups as statistics and preview lists, omitted human reviews, and mixed personal decisions with application activity. The owner selected three stacked sections matching Inbox, Want to Apply and Tracking.

## Decision

Keep the setup checklist, failure alert, execution action, Automation & budget and Latest runs. Replace the middle statistics and previews with one panel containing three named sections.

- Inbox counts current complete AI matches and human reviews whose personal state is still `new`. Reading, evaluation, notes and the historical Processed activity view do not clear a decision; choosing Want to Apply, Applied or Ignore does. Paid-work age deferrals do not hide an already assessed position awaiting a personal decision. Pending, preliminary and stale assessments cannot enter either count.
- Want to Apply counts the owner's saved positions, independently of AI results.
- Tracking counts only tracked applications with no recorded outcome, once at their current Applied, Screening, Interviewing or Offer stage. Closed and untracked applications are excluded; unknown application dates are retained without an explicit date filter. Follow-ups come only from recorded dates on open applications, due today or earlier in the Europe/Berlin calendar. Separate overdue and today labels describe the due count; they are subsets of open applications.

Every count opens its matching owner-scoped list. Inbox uses the optional `decision=waiting` filter with a visible scope notice, native checkbox, safe navigation allowlist, remembered context and pagination. Existing AI-result views retain their historical all-decision behavior. Each Tracking stage shows its count and name only. Tracking adds direct `open` and `followups` views without expanding its permanent tabs or changing existing Offer/history views; filters, pagination and detail return destinations preserve the selected view.

Use the shared semantic palette: sage for nonzero AI matches, peach for human review and overdue follow-ups, muted zeros, neutral saved counts and application stages including open offers. Keep clear labels, native links, keyboard focus, responsive wrapping and text enlargement. No new JavaScript, browser storage, provider work, notifications, schema or paid semantic keys.

## Verification

Focused tests compare counts with their actual destinations, explicit decision changes, tenant isolation, stale/preliminary/older assessments, current stages, closed/untracked offers, recorded due dates, unknown application dates and pagination. Browser checks cover populated/empty decision queues, native filtering/actions, detail return context, mobile/desktop layout, text enlargement and semantic colors.
