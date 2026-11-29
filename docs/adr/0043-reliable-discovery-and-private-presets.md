# 0043 — Reliable discovery and private presets

Status: Accepted

Date: 2026-11-14

## Context

An uncertain AI request could be selected again in a later pipeline, accumulating unconfirmed charges. Freehire buffered arbitrary bodies and accepted infinite retry delays. Repeated capped searches revisited only the newest prefix. Personal searches had one editable plan and built-in starter presets, without a private reusable library.

## Decision

Migration 027 is additive. Atomically attach each paid reservation to its owner, vacancy, stage and semantic key. Reuse valid screening/final caches first. Unconfirmed accounting or interrupted reservations block further requests for that key indefinitely. Known-charge failures have a 24-hour cooldown and at most three automatic attempts, including the first. A single-vacancy **Retry evaluation** with charge acknowledgement authorizes one attempt per needed stage in that run, without releasing earlier reservations, overriding budgets or resetting history. New material posting/criterion/model semantics use new keys; query/weight/budget edits do not. Conservatively guard attributable pre-upgrade failed snapshots with unconfirmed ledger usage; historical rows stay unchanged. Old ledgers without job/snapshot attribution cannot be reconstructed reliably.

On the exclusive Linux main worker/CLI thread, bound each source HTTP attempt to 60 seconds and each AI request to 90 seconds using an interrupting wall-clock timer, including DNS, headers and slow body trickles. Source waits/requests and evaluation starts share a 15-minute processing deadline. Timers never span database transactions. Unsupported threaded HTTP fails closed. Source bodies have 2 MiB wire and decoded limits, strict JSON/encoding checks, fixed origin, no redirects/proxy environment, bounded pacing/retries and finite Retry-After. A requested cooldown of 30 seconds or more ends collection rather than retrying early. Stop later search segments on shared authentication/rate/network/service failures. Completed pages and uncertain AI reservations survive all stops. Final notification delivery is separate and can extend the run past the processing deadline within its existing bounded delivery limits.

Dashboard collection uses approximately 60% of a per-query quota for newest postings and the remainder for persistent backfill. A one-record quota alternates newest/backfill runs; insufficient synonym quotas rotate queries across runs. Checkpoint owner/query cursors with each committed page; failed pages advance nothing. Small overlap reduces offset drift, and reaching the source end/10,000 bound restarts the backfill cycle. Query semantics/age/geography identify cursors, independently of display names or enabled state. The legacy CLI retains its original prefix paging contract. Run results show per-search new/updated/duplicate counts and cap/source-bound coverage. Offset pagination over a changing upstream dataset cannot guarantee exhaustive recall or a consistent snapshot.

Store at most 50 private, named search-plan snapshots per owner. Save as preset, Apply, Duplicate, Rename, Update and Delete are explicit, CSRF/origin-protected mutations with revision guards. Apply replaces active discovery searches only; snapshots of queued runs, preferences, criteria, opportunities and AI caches remain intact. Save/Update do not change the active plan. Individual searches can be disabled without deletion, including pausing all collection while continuing evaluation of existing jobs. Presets and cursors participate in account erasure; associated collection audits are removed before their run references.

## Consequences

No additional credentials, provider services, API-billed reviews or worker infrastructure. A stalled source/provider yields the shared worker. Failed jobs remain reviewable rather than silently receiving poor match scores. Explicit retries can still cost money; retained reservations remain conservative spending estimates. Backfill improves bounded coverage rather than promising complete market discovery. Search library operations never trigger collection, evaluation or notification.

This extends [0042](0042-personal-discovery-and-workspace-completion.md), [0015](0015-isolate-assessment-failures.md), [0016](0016-recency-aware-evaluation-queue.md) and the transport bounds in [0019](0019-provider-contracts-and-private-diagnostics.md).
