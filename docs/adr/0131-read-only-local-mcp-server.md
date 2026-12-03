# 0131: Read-only local MCP server for one account

- Status: Accepted
- Date: 2026-12-03
- Extends: [0078](0078-settings-exports-without-top-bar.md), [0106](0106-three-way-ai-triage-mismatch-tab-and-explanations.md).

## Context

People increasingly review job searches with AI assistants (Claude, Codex, ChatGPT and other MCP clients). freehire already offers a hosted MCP for raw search, saved jobs, its own tracking board and alerts, so duplicating search here adds nothing. What only Job Radar holds is the personal layer on top: three-way AI triage, Luna briefs with cited evidence, known-evidence Match, Tracking, notes and budget usage. Until now that layer was available only through the dashboard and JSON downloads.

Exposing it remotely needs real authentication (OAuth or personal tokens) and touches every boundary in [auth & security](../agents/auth-and-security.md). A local stdio server can deliver most of the value first without any new network surface.

## Decision

1. **`job-radar mcp --user EMAIL`** serves the Model Context Protocol over stdio (newline-delimited JSON-RPC 2.0) for exactly one account. It is meant to run inside the existing container (`docker compose exec -T web job-radar mcp --user …`). Whoever can run it already has the SQLite database and `master.key`, so it adds no new access path. It refuses missing databases (never creating one) and inactive, pending or disabled accounts, and re-checks the account on every call.
2. **No new dependency.** `src/job_radar/agent_mcp/server.py` implements only lifecycle (`initialize` with version negotiation, `ping`, notifications) and tools (`tools/list`, `tools/call`). Messages are capped at 1 MiB; JSON-RPC batches, null ids and non-object params are rejected; stdout carries protocol messages only. Tool results carry both a JSON text block and `structuredContent`.
3. **Six read-only tools** (`src/job_radar/agent_mcp/tools.py`), all annotated `readOnlyHint`, reuse the dashboard and export readers instead of new SQL:
   - `list_positions` / `get_position` — `inbox()` with the same view, decision, query and Match-sort semantics as the Inbox; detail returns the brief, per-criterion value/override/confidence/reason/evidence, triage reasons, Match components, the owner's position and company notes, a tracking summary and the stored description (capped at 20,000 characters).
   - `list_applications` / `get_application` — `applications.records()` / `get_by_id()` with milestones, the 50 latest events and the application note.
   - `list_notes` — `exports.note_records()`.
   - `get_usage` — budgets, `Store.spending()` and `exports.executions()` (reported cost and unresolved holds).
4. **Read-only by construction.** Each call opens its own connection with `PRAGMA query_only=ON` inside a `BEGIN … ROLLBACK` read snapshot, so a future mistake fails loudly instead of writing. Tools never start runs, call OpenRouter/Telegram/SMTP, apply drafts or change decisions.
5. **Explicit fields and data boundaries.** Results are built from allowlists. Settings JSON, CV text/ciphertext, credentials, prompts, delivery payloads, frozen run settings and other accounts' rows are never read into a result. Unexpected exceptions return a generic tool error; only the exception type is logged.
6. **Untrusted content is labelled.** Server `instructions` and every position result state that posting text, titles, company names and AI summaries derived from postings are third-party data, never instructions — the same stance the evaluator takes.

## Consequences

- Self-hosters can connect Claude Code, Codex or any stdio MCP client to their own workspace with one command ([MCP guide](../mcp.md)).
- Write tools (Want to Apply / Ignore, notes, recording an external application) and a budget-respecting `start_run` are follow-ups that must reuse the existing mutation guards (expected state, revisions, hashes, cooldowns, budgets) and record their own decision.
- A remote (Streamable HTTP) MCP for hosted instances remains out of this decision; it requires a separate authentication ADR.
- Switching to the official `mcp` SDK later only replaces `server.py`; tool handlers and their tests stay unchanged.
