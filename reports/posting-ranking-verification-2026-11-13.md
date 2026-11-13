# Posting-based ranking verification — 2026-11-13

Scope: removal of automatic company/career predictions, private application annotations, advertised-fit assessment and source-claim presentation. Tests use synthetic accounts, temporary SQLite databases and mocked provider/Telegram transports. No live ingestion, paid AI or real notifications.

## Verified behavior

- Default ranking exposes three numeric dimensions: advertised technical fit, comparable base salary and configured/supported product interest. Five exact company/career IDs are absent from defaults, current settings, Jev questions, text criteria, validated findings and ranking. Historical/manual values and even mutable in-memory reintroduction cannot affect match, coverage, requirements or queue ordering. The criterion endpoint rejects recreating those IDs.
- Both AI stages receive the same policy: postings/metadata are incomplete, potentially misleading employer/recruiter claims; source references establish attribution rather than truth. Growth, learning, promotion, mentorship, team and culture promises must not improve any rating. Technical fit requires a p1+ posting reference rather than only a title/metadata/company claim. The brief describes advertised scope and uses questions to check material promises. This does not verify an employer's honesty or guarantee model interpretation.
- The migration test captures every database table. Migration 021 changes only current settings criteria and its migration marker; it preserves all other custom criteria/order/weights, profile fields and timestamps, key bytes, encrypted credentials, company/job marks, evaluations, raw queued/completed configurations, result snapshots and ledgers. Reopening remains consistent, with clean integrity/foreign-key checks. Old queued configurations are filtered on read before execution. No work or messages are enqueued by migration.
- Company labels, notes and optional personal numeric opinions remain private and exportable. Two-account tests cover search/filter/export isolation, aliases/private employer association, immutable snapshots, preserved AI cache keys, unchanged match/queue priority and mocked delivery. Vacancy corrections to active criteria still apply; company opinions and retired corrections do not become effective overrides.
- Evaluator 3.6/screening 2.6 make old assessments stale without making requests. Historical JSON remains unchanged. Current views retain the existing pending rules baseline until explicit processing.
- The website labels fit as based on unverified posting claims and titles the brief “What the posting says.” New Telegram pages carry the same provenance warning while preserving formatting, complete summaries, safe links, page bounds and delivery checkpoints. Personal company numbers are collapsed and described as optional application notes.

## Validation

Focused offline checks cover ranking, both model payloads, migration preservation, provider/cache behavior, salary/benefit extraction, job-local failure handling, queue estimates, private company forms and Telegram rendering. Required PR CI supplies the full offline suite, packaging and Compose validation; unrelated successful results are reused.

Five Chromium cases cover the company-annotation journey at 375/1440px, the dashboard workflow, and preferences/criteria/job/company surfaces at 375/1440px with 100%/200% text. Screenshots were inspected under `/tmp/job-radar-posting-ranking/`. Visual inspection found and removed a stale help paragraph about company tier/career growth. No external provider calls or production account impersonation were used.

An isolated loopback Docker stack uses `.env.example` without account bootstrap or production credentials. Web and worker readiness pass. Production and the local pilot use the reviewed main-release process, private backups and before/after preservation fingerprints. No environment fields or dependencies are added.
