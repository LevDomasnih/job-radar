# 0083: Explicit execution choice and setup-ready start

Status: Accepted

Date: 2026-11-19

## Context

A disabled automatic schedule previously counted as configured without a deliberate manual-only choice. Daily-only intervals lacked hourly execution, and new automatic users waited a full interval after saving even when setup was ready. The user requested an explicit choice and confirmed that the first automatic run should start when required setup is complete.

## Decision

Overview has a missing Choose how to run item until the owner saves Manual only or Automatic. Manual-only is a valid completed choice. The schedule editor suggests Automatic every 1 day for an unconfigured owner, but GETs, defaults and migrations never activate work. A native radio group and integer hours/days selector preserve a one-column layout; JavaScript hides and disables irrelevant interval fields in manual mode, with a fully usable native form fallback.

Accept 1–8760 hours or 1–365 days. Saving a newly enabled automatic mode explicitly authorizes a first pipeline as soon as required setup is ready; the visible form explains the saved job/spending limits and potential AI spending. Persist that initial intent and recheck saved CV/target-role/profile, explicit search choice, owner access, revision-bound key status, available AI allowance, and enabled notification/command configuration using the same read-only facts as the Overview checklist. The worker checks blocked initial intents approximately every ten seconds. There are no provider checks on GET or automatic paid retries.

The worker atomically queues one full pipeline with current owner settings, clears its first-run intent and advances the next time by the exact interval. It never overlaps account work or catches up missed intervals. Routine runs retain the existing admission/reservation rules. A manual pipeline requested through the website or private bot satisfies a pending first-run intent, including when Automatic is selected while that pipeline is already active. Consume that intent and advance the next time in the same transaction; preserve the manual run’s ownership so disabling a schedule cannot cancel it. This avoids an immediate second pipeline after a manual startup. A ready owner can also start a manual pipeline from Overview in either mode; direct manual execution and existing run admission remain compatible. Active-run links remain visible during setup changes.

Equivalent intervals (24 hours and 1 day) preserve cadence. Changed recurring intervals restart the countdown; enabling or shortening requires recent authentication, rechecked against live settings under the write transaction. Owner saves cannot clear administrator holds. Releasing an administrator hold preserves its existing one-interval delay and manual-only behavior. Disabling cancels only the queued last scheduled run, preserving manual/started work.

Migration 005 is additive: retain existing enabled cadence, interval and admin holds, mark enabled schedules as explicitly chosen, and introduce no initial-run intent for them. Disabled or absent schedules request one explicit choice because old disabled rows do not reliably prove owner intent. Retain the historical day column for compatibility; current readers and the worker use exact value/unit fields. Legacy native day-based POSTs remain accepted with their historical first-interval behavior. Schedules stay outside settings snapshots and paid cache keys; private data, run/cost histories and owner erasure remain intact.

This supersedes the execution-choice/initial-cadence portions of [0039](0039-scheduled-pipelines-and-email-opt-out.md) and implicit manual readiness in [0077](0077-reusable-guide-and-overview-configuration.md).

## Consequences

Setup cannot appear complete before the execution choice is saved. Automatic users can finish setup in any order and receive one initial run without returning to Schedule. The shared readiness calculation prevents Overview from claiming readiness while the first automatic run still lacks an input. Runtime service outages and administrative holds retain their operational surfaces. Offline migration, concurrency, restart, auth, owner and browser checks cover the changed durable behavior; no production ingestion or paid provider tests are needed.
