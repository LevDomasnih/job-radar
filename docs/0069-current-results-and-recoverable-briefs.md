# 0069: Current results and recoverable briefs

Status: Accepted

Date: 2026-11-17

## Context

The follow-up review of the pre-launch refactor found inconsistent handling of manual corrections and current semantic caches, CLI geography leaking into dashboard attendance labels, incomplete raw Jev validation and a key-publication race.

## Decision

Use one effective requirement-failure policy for local exclusion and brief selection. Recheck live owner corrections after screening; derive run exclusion counts from the stored owner-corrected result snapshot. Distinguish `brief_skipped` from `complete` and preliminary `screened` assessments. A skipped brief satisfies current processing only while the current requirement decision still permits skipping it. A correction can make it pending again, but only a subsequently authorized run can request the brief. Reuse the screened assessment; corrections never enter paid keys or start work on their own.

Inbox and application-time match snapshots choose the owner/job/current semantic-key evaluation, even when another key has a newer result. Keep unrelated evaluations as history. Prepared views fingerprint the selected result's actual bytes and timestamp.

Extract generic attendance evidence separately from CLI opportunity pools. Keep existing CLI classification semantics; dashboard rules and paid semantic keys no longer depend on the CLI classifier version or raw relocation metadata. Dashboard rules have their own version. Increment evaluation/screening versions for the changed context, state and validation contracts; weights and private notes remain outside paid keys.

Check each raw Jev score against 0–2 and confidence against 0–1 before scaling or combining. Reject booleans, invalid types and non-finite/out-of-range values while preserving numeric zero and existing charge retention.

Create private encryption keys in a temporary file in the destination directory, flush/sync it, then publish with an atomic no-replacement hard link and sync the directory. Concurrent creators read the winning complete key. A crash before publication leaves no invalid final key; existing invalid keys and symlinks remain refused, never replaced.

## Consequences

The small Python/SQLite architecture and native/browser workflows remain. No new SQL migration or automatic database reset is introduced. The pre-launch baseline's explicit production reset/export decision remains required by 0068. Existing historical snapshots are not rewritten. Regression tests cover correction timing/recovery, owner isolation/current caches, generic attendance, malformed provider values, concurrent key publication and interrupted creation.
