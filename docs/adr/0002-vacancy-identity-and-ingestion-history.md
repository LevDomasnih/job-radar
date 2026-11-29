# 0002: Source identity, idempotent ingestion and audit history

- Status: Accepted
- Recorded: 2026-11-08

## Context

Vacancies overlap across searches and recur on repeated ingestion. Source dates can refresh, metadata can change and jobs can disappear from search without closing. Filtering must be re-runnable as rules improve.

## Decision

Use freehire `public_slug` as the unique external job identity. Preserve upstream ATS identifiers separately. Do not merge different slugs merely because company/title/location look alike.

Persist normalized fields and the complete original job JSON. Keep source posting, discovery and update dates separate from local first-seen, last-seen and last-material-update timestamps. Hash normalized material content, excluding raw-payload churn and the source update timestamp, to distinguish new, changed and repeated records. Unchanged observations update last-seen without moving first-seen or last-material-update.

Represent search membership with a persistent many-to-many table. Snapshot each run's effective configuration, counters, status and errors; record exact request parameters and response metadata per committed page. Commit page upserts, classifications and page audit rows together.

Store classifications separately by job and classifier version. Apply ordered, forward-only SQL migrations and use SQLite's online backup API. Do not infer closure from missing search hits or one failed application URL; preserve explicit source closure when provided.

## Consequences

Repeated ingestion is idempotent and overlapping segments remain auditable. Query changes do not erase historical matches. Raw source data can be reprocessed without more API calls, while distinct-slug cross-postings remain available for review rather than being silently merged.

The database stores the latest raw payload rather than every historical raw body. Classification history is per version; same-version reprocessing replaces that version's result. Abrupt interruptions can leave a running audit entry even though earlier pages committed. Backup and restore procedures are in [operations](../operations.md).
