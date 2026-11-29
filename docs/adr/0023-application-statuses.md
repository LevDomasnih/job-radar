# Personal application statuses

Status: Accepted
Extended by: [0041](0041-manual-application-tracker-and-funnel.md) for application milestones, outcomes and cohort insights.
Date: 2026-11-12
Supersedes: shortlist terminology and state deferrals in [0016](0016-recency-aware-evaluation-queue.md).

## Context

Users need to distinguish opportunities they want to apply to from those they have already applied to. Saved and Dismissed are renamed for that workflow, and snoozing is removed.

## Decision

Further review of Want to Apply jobs is superseded by [0087](0087-want-to-apply-ends-ai-review.md): the owner's decision ends AI review, including targeted actions. Existing records and personal status remain intact.

Use four account-owned statuses: New (`new`), Want to apply (`want_to_apply`), Applied (`applied`) and Ignore (`ignore`). Every vacancy can be moved freely between these states in its detail page. Status changes record the user's tracking choice; they do not submit an application, change fit scores, invalidate AI caches, create work or send messages.

Migration 015 maps current Saved to Want to apply, Dismissed to Ignore and Snoozed to New. Preserve notes, labels, overrides, timestamps and historical run/delivery snapshots. Keep the old `snoozed_until` column as inert historical data; no current form, query or queue behavior uses it. Retired status values cannot be submitted by an old form. Old bookmarked filters resolve to their new counterparts; a Snoozed bookmark opens New.

Applied and Ignore are deferred from automatic assessment and new digest selection. A live status change is rechecked before the next job starts. An in-flight request may finish. Explicit single-job evaluation retains the existing queue bypass and normal budgets/caches. Want to apply keeps Saved's age-limit bypass and older-lane priority. Status is independent of relevance and source closure.

Applied jobs remain visible in All opportunities and their own Applied view. Ignore is hidden from ordinary views and available in its own view. Cards show the user's status separately from assessment/queue indicators. Current exports use the new IDs. Historical queue reasons/lanes remain readable without rewriting archived snapshots.

## Consequences

The dashboard supports basic application tracking with no additional provider or credential. Status is private to the current account. No submission automation, application dates or further recruitment stages are introduced. Notes and labels remain available for those details.
