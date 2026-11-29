# 0046: Fast workspace reads

Status: Accepted. Extends [0031](0031-progressive-workspace-navigation.md).

Date: 2026-11-15

## Context

The supplied browser trace showed tiny workspace responses waiting 1–3.7 seconds before download. A read-only profile of the existing 232-job inbox reproduced 2,787 SQL statements and about 1.7 seconds of server work. Inbox, Overview and Company notes repeatedly resolved the same companies and reclassified every posting. Synchronous work in asynchronous GET handlers blocked other requests; opening an initialized Store also unnecessarily acquired a write transaction for every applied migration. Crossing sidebar links generated canceled prefetch requests whose server work continued.

## Decision

- Retain FastAPI/Jinja and existing progressive navigation. Offload the heavier SQLite/render GET handlers and middleware session reads/renewal to the bounded framework thread pool, with connections created/closed inside each operation. Do not share SQLite connections across threads.
- Batch company identities, private evidence/marks, assessment identities and retry barriers once per read. Preserve private ownership, active product versions, source ordering/limits, historical billing guards and discovery membership. Detail reads select only their requested vacancy; compact lists omit description/raw source JSON. Full detail/export interfaces retain both.
- Use a per-application, owner-scoped LRU bounded by 4,096 entries and 32 MiB of encoded payload. Cache deterministic fallback assessments by material ingestion hash, classifier inputs and semantic configuration. Build semantic key serializers once per batch while retaining exactly the existing paid evaluation keys and versions.
- Reuse prepared inbox data only after comparing a fingerprint of the actual current settings, selected job/evaluation/annotation rows, application summaries, company/evidence records and billing inputs. Read these under one SQLite snapshot; do not use a TTL, latest ID/timestamp, session activity or worker heartbeat as proof of freshness. Decode fresh objects for callers. Recompute posting age, closure, evidence expiry and retry cooldown as time passes. Clear this owner's entries on account deletion request. Never cache credentials, authentication decisions, private HTML or rendered responses.
- The paid worker retains live checks and atomic reservations before requests. Runs-page estimates may batch/reuse pure inputs; estimates still have no authority to spend and cannot override live cancellation, admission or billing checks.
- Skip already-applied migrations before requesting a write lock. Recheck missing migrations under the existing write lock for concurrent startups. No schema or migration version changes.
- Wait 120 ms for intentional pointer/keyboard hover before prefetch, cancel pending intent on leaving, and retain only the existing one unused five-second response. Keep the authenticated/CSRF-protected context check before displaying it. Resolve remembered inbox filters in one enhanced GET using a validated same-path canonical response header; native navigation retains its redirect.
- Remove the routine “Opening view…” label. Keep the current screen, accessibility busy state, superseded-request cancellation and explicit network error/retry. Preserve native links, history, unsaved-form guards, mobile navigation and UI/owner revision checks.

## Consequences

Repeated navigation avoids thousands of queries and repeated regex classification. Current data and permission checks remain authoritative. Cache misses after new material/profile inputs or process restart still cost more, and network latency plus browser rendering prevent a universal 100 ms guarantee. This is a responsiveness target, not a deadline that discards work or weakens privacy. The cache is disposable, process-local and never persisted; it adds no provider calls or dependency. The bounded encoded-payload budget excludes transient request objects/Python overhead.

[Verification and measured limits](../../reports/fast-navigation-verification-2026-11-15.md).
