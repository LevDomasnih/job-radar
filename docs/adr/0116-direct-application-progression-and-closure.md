# 0116: Direct application progression and closure

- Status: Accepted
- Date: 2026-11-26
- Supersedes the primary stage-editor interaction in [0115](0115-dedicated-tracking-workspace-and-shared-notes.md).

## Context

Choosing a stage and date for every update made routine Tracking progress feel like editing a record. The stage and closure controls also competed with the read-only progress display. The user requested two main actions: proceed to the next stage, or close with a reason and optional note.

## Decision

- Keep the stage path read-only. Put Application actions in a separate left-column section alongside the visible notes, above Next action and Activity. Stack these sections on narrow screens.
- Show a direct `Proceed to Screening`, `Proceed to Interviewing` or `Proceed to Offer` POST. The server computes the immediate successor, checks the submitted target, owner, record identity and revision, and records the owner's current local date. Never infer skipped stages or replay a stale submission. Offer is the final active stage and has no proceed action.
- Close application opens a native disclosure with a required Reason selection and an optional, bounded plain-text note. Start with an unselected reason. Existing outcome categories remain authoritative; accepted/declined offers appear only at Offer. Keep the recorded stage and use today's local date for a new closure. No JavaScript changes the stage when a reason is selected.
- Reuse the existing outcome, closure-note and activity storage without a schema migration. A note remains optional and is rendered as escaped text. Closed applications offer Reopen application and Edit closure, preserving the closure date on edits (including unknown historical dates).
- Put Correct stage and Edit dates under Application details. Explicit corrections may skip or reverse stages; preserve the existing chronology, milestone and history rules. Existing revision-checked direct clients keep their progress/close contract.
- Retain native forms, CSRF/origin checks, dirty-form guards, source/manual tenant boundaries and visible shared notes. No AI, notifications or background work.

## Consequences

Routine progress takes one action and cannot skip a stage or advance twice from the same form. Closing cannot silently pick Rejected or move an application to Offer. Historical entry and mistake correction remain available through secondary controls. An application already at Offer remains active until the user explicitly records its outcome.
