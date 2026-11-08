# Documentation

## Guides

- [Functionality plan](functionality-plan.md): draft proposal for cheap AI evaluation, extendible criteria, multiple ratings, Telegram digests and an authenticated dashboard; not implemented.
- [Usage](usage.md): installation, CLI commands, configuration and public API behavior.
- [Operations](operations.md): persistence, migrations, backups, tests, packaging and GitHub setup.
- [Project guide for agents](../AGENTS.md): module map, data flow, entities and maintenance invariants.

## Design decisions

| ID | Decision | Status |
| --- | --- | --- |
| [0001](0001-python-cli-and-sqlite.md) | A local Python CLI with SQLite | Accepted |
| [0002](0002-vacancy-identity-and-ingestion-history.md) | Source identity, idempotent ingestion and audit history | Accepted |
| [0003](0003-evidence-based-classification.md) | Deterministic classification with explicit uncertainty | Accepted |
| [0004](0004-quality-evaluation-before-ai.md) | Evaluate discovery quality before adding AI | Accepted |

Decision records document the existing MVP architecture. Their dates are the dates the decisions were recorded. Use the next unused four-digit ID and a short kebab-case filename for a new decision. Include status, date, context, decision and consequences. Link superseding records in both directions and update this index.

## Experiment evidence

- [Ingestion quality report](../reports/ingestion-quality.md): statistics, reviewed examples, shortlist and recommendation.
- [Experiment findings](../reports/experiment-findings.md): coverage, limitations and query refinement.
- [Verification snapshot](../reports/verification.json): recorded tests, database checks and idempotency results.

Reports are dated observations of the collected sample. They do not establish continuing vacancy availability or recall across the job market.
