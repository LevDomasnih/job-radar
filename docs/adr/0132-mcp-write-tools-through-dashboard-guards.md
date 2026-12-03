# 0132: MCP write tools through the dashboard's guards

- Status: Accepted
- Date: 2026-12-03
- Extends: [0131](0131-read-only-local-mcp-server.md), [0088](0088-all-personal-decisions-stop-review.md), [0115](0115-dedicated-tracking-workspace-and-shared-notes.md).

## Context

The read-only MCP server ([0131](0131-read-only-local-mcp-server.md)) lets an assistant review a workspace, but the person still has to open the dashboard for every decision, note, application update or run. The point of an assistant is to work through the Inbox and Tracking in conversation. Each of those mutations already has guarded platform code (expected state, revisions, content hashes, run admission). The risk is an MCP path that bypasses or re-implements those guards.

## Decision

1. **Read-only by default; opt-in `--allow-writes` server switch.** `job-radar mcp --user EMAIL` exposes only the 6 read-only tools unless `--allow-writes` is explicitly passed. Without `--allow-writes`, write tools are omitted from `tools/list`, rejected at both the server dispatch layer (`INVALID_PARAMS`) and `tools.call()`, and every call opens SQLite strictly via `Store(..., readonly=True)` — giving autonomous/auto-approved agents hard read-only enforcement at the server boundary.
2. **Five write tools** join the six read tools in `src/job_radar/agent_mcp/tools.py` when `--allow-writes` is set. Each runs inside one `Repository.transaction()` (`BEGIN IMMEDIATE`) that re-checks the account first, so any failure rolls back the whole call:
   - `set_decision` — `job_states.change_state()`: the decision change and expected-state/application-revision checks moved out of `POST /jobs/{id}/state` into the platform and are shared by the route and MCP (same messages and status codes, while the route still pre-validates state enums before opening a write lock). Moving a position out of `applied` requires `application_revision` so concurrent Tracking edits are not overwritten. `applied` creates/restores the Tracking record through `applications.sync_state()`, and every decision stops further review under [0088](0088-all-personal-decisions-stop-review.md).
   - `save_note` — position/company notes by `job_id` (scope-checked with `discovery.in_scope`) and application-scoped notes by `application_id` (not manual position/company notes), rejecting mismatched ID arguments, through `save_position_note_text`, `save_company_note_text` and `save_application_scope_note`. `append` composes text from the value read inside the same transaction (and enforces `expected_hash` if supplied). `replace` requires the `expected_hash` returned by `get_position`/`get_application`; stale hashes fail with the dashboard's conflict message. Note versions are recorded as usual.
   - `record_application` — `applications.create_manual()` with its validation, URL de-duplication and source-position checks; nothing is submitted to employers.
   - `update_application` — `applications.update_by_id()` for `advance`, `progress`, `close`, `reopen`, `followup` and `note`, requiring the current `revision`. Event editing, deletion and position edits stay dashboard-only.
   - `start_run` — `Store.enqueue()` for `pipeline`, `collect` or single/batch `evaluate`, plus the dashboard's setup-complete check. `pipeline` and `evaluate` require `confirm_ai_spend: true` (an assistant-side guardrail; users are advised in `docs/mcp.md` not to auto-approve `start_run` or destructive writes in their MCP client, since untrusted posting text can attempt prompt injection). Uncertain-billing retries (`retry_ai`), refresh scopes and delivery retries are not exposed. Budgets, reservations and cooldowns are enforced by the worker exactly as for dashboard runs.
3. **Read results carry the guard values** writes need: `decision`, application `revision`, `position_note_hash`, `company_note_hash` and `application_note_hash` (SHA-256 of the current text, as in the dashboard).
4. **Annotations tell clients what to confirm.** Read tools are `readOnlyHint`; writes are not; `save_note` is `destructiveHint` (replace overwrites, versions remain); `start_run` is `openWorldHint` (OpenRouter spend). Server `instructions` say to pass the last-read guard value, re-read on conflict instead of retrying, and ask before `start_run`.
5. **Only fixed platform validation messages** (`StateChangeError`, `TrackerError`, `NoteError`, `enqueue` admission messages) reach the client; other exceptions stay a generic tool error.

## Consequences

- An assistant can triage, annotate, track applications and queue runs without the dashboard, with the same conflict and tenant guarantees.
- Every future MCP mutation must call a guarded platform function shared with the dashboard; route-only guards are moved into `platform/` first.
- Remote MCP for hosted instances still needs its own authentication decision.
