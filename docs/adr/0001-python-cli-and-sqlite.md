# 0001: A local Python CLI with SQLite

The CLI-only scope was superseded by [decision 0007](0007-python-dashboard-and-private-compose.md). Python, SQLite and the existing CLI remain in use.

- Status: Accepted
- Recorded: 2026-11-08

## Context

The MVP needs vacancy ingestion, deterministic filtering, persistence and source-quality evaluation for one candidate. It does not require a dashboard, multiple users or continuous service operation.

## Decision

Use Python 3.12+, uv and a standard-library `argparse` CLI. Use httpx for HTTP, Pydantic for external/configuration validation, PyYAML for configuration, SQLite for durable local state, pytest for tests and standard logging.

Keep API access, normalization, ingestion orchestration, filtering, storage and reporting in separate modules within one Python package. Store search/profile settings in `config/`, local runtime data in ignored `data/`, experiment artifacts in `reports/` and durable design documentation in `docs/`.

Run the CLI on demand with no web frontend, scheduler, deployed service or distributed infrastructure. Preserve the dependency lockfile for reproducible installation.

## Consequences

Installation and operation remain small and inspectable. SQLite provides transactions and explicit migrations without another service. Invocation paths and local storage are the operator's responsibility; multi-user access and continuous scheduling would require a separate design decision.

The module map and maintenance entry points are in [AGENTS.md](../../AGENTS.md). Future evaluators can consume stored descriptions through the existing interfaces without replacing ingestion or storage.
