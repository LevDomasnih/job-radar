# 0007: Server-rendered dashboard and private Compose services

- Status: Accepted
- Recorded: 2026-11-08
- Private-only production topology superseded by [0008](0008-reviewed-public-deployment.md); the private default remains supported.
- Extends and supersedes the CLI-only scope in [0001](0001-python-cli-and-sqlite.md).

## Context

Configurable criteria, write-only secret forms, evidence review and multi-user feedback need a custom authenticated interface. The existing repository and VM use Python, SQLite and Docker Compose.

## Decision

Retain the CLI and Python package. Add a FastAPI/Jinja dashboard with responsive local CSS and minimal JavaScript. Use shared domain/services for ranking, queueing and persistence. This avoids a separate frontend build and makes forms usable without a client-side framework. A custom inbox supports arbitrary rubric dimensions and corrections without relying on an unverified freehire custom-score interface.

Deploy web and worker services from the same reproducible image. Bind web only to host loopback; worker has no published port. Use an unprivileged UID, read-only container filesystems, dropped capabilities, persistent data mount, restart policies and health checks. Public HTTPS requires a chosen hostname, reverse proxy, allowed Host/origin configuration and Secure cookies; no public exposure or network-access reconfiguration is part of this deployment.

## Consequences

The service can run privately on the existing VM and reuse the collected database. Backup and restart checks must cover application data and the encryption key. Source discovery remains shared and its initial segments still focus on senior engineering and Europe-remote opportunities. Dashboard and CLI share storage without requiring Node, Redis or an additional database service. Scheduled runs, bot actions, external company crawling and automated applications remain later work.
