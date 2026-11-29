# 0067: Bound request, transaction and delivery work

Status: Accepted

Date: 2026-11-17

## Context

The comprehensive review at `e6ca6c8` found ten defects spanning input limits, web responsiveness, settings concurrency, private backups, live refresh identity, salary evidence, worker health, Telegram transport, dependency security and manual requirement overrides. The application is not yet in use. This change fixes those defects without introducing a new persistence or frontend framework. Broader removal of historical entities and migrations is described separately in [the refactoring plan](refactoring-plan.md).

## Decision

All form readers count actual streamed bytes and enforce a twenty-second receive/parse deadline before parsing. Normal forms allow 128,000 bytes and 300 fields; Location retains 900 fields. CV uploads retain their separate two-upload admission, 5 MiB plus multipart allowance, eight fields, file cleanup and isolated parser. URL-encoded forms enforce field counts too. Declared Content-Length remains an early rejection optimization.

Synchronous page and mutation operations run in FastAPI's worker pool with operation-owned SQLite connections. Async form dependencies retain CSRF and origin validation. Password operations have two process-local admission slots held through response execution; excess work returns 429. Optional Google and connection HTTP requests remain async, with database stages offloaded independently. Never move a SQLite connection between threads or hash a password under a write transaction.

Connection and setup saves read and merge live settings under `BEGIN IMMEDIATE`. Connection password confirmation happens before the write lock; if a concurrent change creates a new confirmation requirement, the transaction fails and asks for confirmation. `Store.save_settings` joins an existing transaction instead of committing it. Related notification/setup writes commit with their settings.

Backup files are reserved with exclusive creation and mode 0600; newly created destination directories use 0700. An existing file or symlink is never overwritten. SQLite's online backup remains the copy mechanism.

Navigation and live refresh share account/UI document validation. Refresh also checks the HTML response type and final local URL, enforces a ten-second total fetch/body timeout, and loads a fresh document on context mismatch. Draft/focus/scroll protections remain.

Annual base-pay comparison can use a narrowly recognized explicit salary clause from the supplied posting, with currency, amount/range and annual period together. Direct posting passages are cited, including clauses crossing passage boundaries. Unlabelled upstream salary ranges remain unclassified; unsupported, conflicting or ambiguous pay stays unknown. Both deterministic and AI validation paths use the same comparison. Evaluator/screening versions become 3.9.0/2.9.0 so cached old decisions are not reused as new ones. This is source attribution, not independent verification of employer claims.

Source attempts checkpoint worker/run heartbeats between bounded requests/retries and during long configured pacing waits, outside HTTP signal deadlines and page transactions. A blocked request still ages naturally; a separate heartbeat thread does not conceal a stuck worker.

Telegram digest and bot transports stream at most 65,536 response bytes (512 KiB for a poll batch of up to twenty Unicode messages) with a twenty-second absolute HTTP deadline and no automatic send replay. Unsupported response encodings fail closed. Digest uncertainty and accepted-page checkpoints remain durable. Synchronous deadlines require the existing Linux main-thread worker; async bot requests use an asyncio deadline.

Manual requirement overrides govern both visible requirement lists and automatic exclusion. `met` and `unknown` supersede an older AI `unmet`; explicit manual `unmet` excludes when auto-rejection is enabled. Without an override, the existing confidence threshold applies.

Cryptography is pinned to the patched 50.x series, at least 50.0.2. Browser workflows run in their own CI job using Chromium and WebKit. Removed company research helpers had no application or test callers; retained archive readers remain until the planned schema cleanup.

## Consequences

The app keeps FastAPI, server-rendered templates, vanilla JavaScript, SQLite and one durable worker. Request/password overload is explicit rather than event-loop blocking. Salary extraction intentionally covers a limited set of explicit English/German formats and can return unknown for valid unsupported disclosures. Worker health continues to indicate bounded forward progress. No live source/provider calls, messages, deployment, destructive database reset or historical schema rewrite are part of this remediation.
