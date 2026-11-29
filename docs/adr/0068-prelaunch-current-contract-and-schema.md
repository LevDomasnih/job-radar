# 0068: One dashboard contract and a clean pre-launch schema

Status: Accepted; implementation validation recorded in the linked report

Date: 2026-11-17

## Context

The application has not entered use. Successive dashboard profile, location, ranking and company-research designs left compatibility readers, archived entities, fixture-only production writers and 32 migrations. The user authorized the [refactoring plan](refactoring-plan.md), including entity and migration changes before launch.

## Decision

Use one CV-backed dashboard contract: target roles, optional experience/skills/education/filtering notes, complete destination alternatives, shared languages and known-evidence ranking. Settings and queued snapshots carry `snapshot_version: 1`; unsupported JSON snapshots fail explicitly. The independent `config.Profile`, deterministic classifier and Germany engineering CLI remain supported.

Remove retired profile/current-title/structured-education conversions, relocation/sponsorship editors, historical matching-policy branches, structured company observations/products/marks/aliases/associations/research and ordinary invitations. Source companies contain only identity, source name and update time. Plain company notes stay private and never enter evaluation. Private first-administrator bootstrap remains.

Replace the historical SQL with `001_prelaunch.sql`, preserving source history, owner references, application constraints, attempt/reservation attribution and independent channel checkpoints. The [generated inventory](../schema-inventory.md) describes the remaining entities. Database open rejects pre-baseline and unversioned populated databases without deleting their data. Existing baseline databases use a read-only schema fast path so readers do not wait for unrelated writers. Future releases add forward-only migrations; this baseline must not be rewritten after launch.

Use `Repository.transaction()` for explicit operation ownership: the outer operation starts `BEGIN IMMEDIATE`, commits or rolls back; nested helpers join without committing their caller. Read snapshots request `write=False`. Password hashing, document parsing and external requests stay outside write transactions. Settings writes increment a revision; whole-document operations may require an exact expected revision, while section forms merge live settings under the write lock. CV replacement and run enqueue preserve encrypted, owner-bound frozen context.

Split web composition from login, account, preferences/criteria, connections, opportunities/notes and run/history routes. Split inbox reads, result storage, execution and notification delivery into direct modules. Do not keep compatibility re-export modules or introduce an abstract pipeline/container. Owner visibility includes discoveries, private state, evaluations, attempts, applications and run results; merely opening a position or adding a company-wide note is not processing activity.

Keep native server-rendered forms. Browser modules isolate owner/deployment validation, the CV picker/drop surface, criterion switch transport and live-region replacement. Navigation remains the coordinator for pending saves, history, dirty forms and refresh. Shared deadlines are cleared in `finally`; private state never enters browser storage. Asset revisions include every JavaScript module.

Replace tests for removed contracts with current profile/destination/snapshot tests and fresh-schema/refusal/reopen/concurrent-initialization/backup checks. Retain security and failure coverage for ownership, parser isolation, actual-byte/deadline bounds, atomic writes, billing uncertainty, cancellation and channel recovery. Email preview HTML lives under `tests/fixtures`, independent from generated reports.

## Development reset and release

Only disposable data was used to validate the baseline. `scripts/develop.sh reset --confirm` stops the current branch's Compose project and deletes that branch's `.development/<branch-slug>` database, encrypted uploads and master key. It refuses symlinked development directories. It never resets `data/`, another branch or a database during open/startup. Run `scripts/develop.sh up` to create fresh development data afterward.

An existing historical database must first be exported/backed up using its previous release if its contents matter. This change supplies no automatic conversion or import path. Production deployment requires an explicit operator decision about a fresh database; deployment or deletion of existing data is not part of this refactoring task. See [operations](../operations.md).

## Consequences

The dashboard has fewer representations and no archived research capability. The schema intentionally breaks compatibility with pre-launch development databases; this is safer than silently interpreting or erasing them. Financial attempts, reservations, evaluations, runs, sessions and channel outboxes remain distinct because they capture different ownership and failure boundaries. Historical ADRs remain design history; their dashboard compatibility clauses are superseded by this decision. Their security, privacy, budget and native-fallback requirements still apply.

Verification: [refactoring report](../../reports/prelaunch-refactoring-2026-11-17.md).
