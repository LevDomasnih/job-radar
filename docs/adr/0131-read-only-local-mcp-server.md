# 0131: Read-only local MCP server for one account

- Status: Accepted
- Date: 2026-12-03
- Extends: [0078](0078-settings-exports-without-top-bar.md), [0106](0106-three-way-ai-triage-mismatch-tab-and-explanations.md).

## Context

People increasingly review job searches with AI assistants (Claude, Codex, ChatGPT and other MCP clients). freehire already offers a hosted MCP for raw search, saved jobs, its own tracking board and alerts, so duplicating search here adds nothing. What only Job Radar holds is the personal layer on top: three-way AI triage, Luna briefs with cited evidence, known-evidence Match, Tracking, notes and budget usage. Until now that layer was available only through the dashboard and JSON downloads.

Exposing it remotely needs real authentication (OAuth or personal tokens) and touches every boundary in [auth & security](../agents/auth-and-security.md). A local stdio server can deliver most of the value first without any new network surface.

## Decision

1. **`job-radar mcp --user EMAIL`** serves the Model Context Protocol over stdio for exactly one account. It is meant for self-hosters and host operators running locally (e.g. `docker compose exec -T web job-radar mcp --user …`, or an isolated ephemeral `docker compose run --rm -i --no-deps --entrypoint job-radar web mcp --user …` on busy multi-user hosts). Whoever can run it already has the SQLite database and `master.key`, so it adds no new access path. It refuses missing or unmigrated databases (never creating or migrating one) and inactive, pending or disabled accounts, and re-checks the account on every call.
2. **Official `mcp` Python SDK.** `src/job_radar/agent_mcp/server.py` uses `mcp.server.lowlevel.Server` and `mcp.server.stdio.stdio_server` (`mcp>=2.3,<3`, without the `[cli]` extra). `stdio_server` keeps stdout protocol-only (diverting fd 0/1 while serving), while synchronous SQLite handlers run in worker threads via `anyio.to_thread.run_sync`. Tool results carry both a JSON text block and `structuredContent`.
3. **Six read-only tools** (`src/job_radar/agent_mcp/tools.py`), all annotated `readOnlyHint`, reuse the dashboard and export readers instead of new SQL:
   - `list_positions` / `get_position` — `inbox()` with the same view, decision, query and Match-sort semantics as the Inbox, backed by a bounded process-local `Baselines` cache (8 MiB / 512 entries) so `list_positions` skips bulk `jobs.description` scans and repeated rule-baseline recomputation; detail returns the brief, per-criterion value/override/confidence/reason/evidence, triage reasons, Match components, the owner's position and company notes, a tracking summary and the stored description (capped at 20,000 characters).
   - `list_applications` / `get_application` — `applications.records()` / `get_by_id()` (tracked applications only) with milestones, the 50 latest events and the application note.
   - `list_notes` — `exports.note_records()`.
   - `get_usage` — budgets, `Store.spending()` and SQL-bounded `exports.executions(..., limit=...)` (reported cost and unresolved holds).
4. **Read-only by construction.** Each call opens its own SQLite connection with `Store(db_path, readonly=True)` (`mode=ro` URI + `PRAGMA query_only=ON`, skipping `chmod`/`WAL`/migrations while verifying `schema_migrations` read-only) inside a `BEGIN … ROLLBACK` snapshot, so a future mistake fails loudly instead of writing and idle clients never pin WAL checkpoints. Tools never start runs, call OpenRouter/Telegram/SMTP, apply drafts or change decisions.
5. **Explicit fields and data boundaries.** Results are built from allowlists, and integer IDs are bounded to signed 64-bit SQLite integers. Settings JSON, CV text/ciphertext, credentials, prompts, delivery payloads, frozen run settings and other accounts' rows are never read into a result. Unexpected exceptions return a generic tool error; only the exception type is logged.
6. **Untrusted content is labelled.** Server `instructions` and every position result state that posting text, titles, company names and AI summaries derived from postings are third-party data, never instructions — the same stance the evaluator takes.

## Consequences

- Self-hosters can connect Claude Code, Codex or any stdio MCP client to their own workspace with one command ([MCP guide](../mcp.md)), without affecting hosted multi-user web traffic.
- Write tools (Want to Apply / Ignore, notes, recording an external application) and a budget-respecting `start_run` are follow-ups that must reuse the existing mutation guards (expected state, revisions, hashes, cooldowns, budgets) and record their own decision.
- A remote (Streamable HTTP) MCP for hosted multi-user instances remains out of this decision; it requires a separate authentication, rate-limiting and stateless-session ADR, and can build directly on the official `mcp` SDK.
