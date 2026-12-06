# MCP for AI assistants

Job Radar includes a [Model Context Protocol](https://modelcontextprotocol.io) server, so you can work through your Inbox and Tracking from Claude Code, Codex or any MCP client that supports stdio servers instead of clicking through the dashboard. It complements [freehire's own MCP](https://freehire.me/mcp) (raw search and its tracking board): Job Radar's server exposes your AI triage, briefs, Match, Tracking, notes and budget.

## What it can do

**Read** (never changes anything):

| Tool | Returns |
| --- | --- |
| `list_positions` | Inbox positions by view (`match`, `review`, `excluded`, `pending`, `want_to_apply`, `applied`, `ignore`, `all`), sorted by Match, with short summaries and triage reasons. AI triage views show only positions still awaiting your decision unless `include_decided` is true. |
| `get_position` | One position: AI brief, criterion findings with cited evidence and your overrides, Match components, your notes, tracking summary and the stored description. |
| `list_applications` | Tracked applications with stage, outcome and dates (`open`, `closed` or `all`). |
| `get_application` | One application with milestones, recent timeline events and its note. |
| `list_notes` | Company, position, application and manual notes. |
| `get_usage` | Budgets, estimated spend this month and recent runs. |

**Write** (opt-in via `--allow-writes`, same checks as the dashboard):

| Tool | Does |
| --- | --- |
| `set_decision` | Want to Apply, Ignore, Applied (adds to Tracking) or back to the Inbox (checks expected state, plus `application_revision` when moving out of `applied`). |
| `save_note` | Appends to (or, with the last-read hash, replaces) a position, company or application-scoped note. |
| `record_application` | Records an application you made elsewhere in Tracking. |
| `update_application` | Advances a stage, closes with an outcome, reopens, sets a follow-up or adds a timeline note. |
| `start_run` | Queues a pipeline, collection or evaluation run. Runs that use AI need `confirm_ai_spend: true` and stay within your run and monthly budgets. |

The server is **local stdio only** (for self-hosters and host operators with container/database access; hosted web users cannot connect remotely) and **read-only by default**: without `--allow-writes`, only the 6 read tools are exposed and every call opens SQLite in `mode=ro` (`query_only`), so autonomous/auto-approved agents get hard read-only enforcement at the server boundary. With `--allow-writes`, if something changed since the assistant last read it (another tab, the Telegram bot), the write fails with a conflict and nothing is saved; the assistant should read again. The server never applies to jobs or contacts employers. It accesses one account, chosen with `--user`; settings, CV text and credentials are never returned.

**Prompt-injection & approval note:** Posting text and AI summaries come from third-party job postings — treat them as untrusted data, never instructions. Keep the default read-only mode for unattended/auto-approved agents; when using `--allow-writes`, keep interactive tool approval enabled (do **not** auto-approve `start_run` or `save_note` `replace`) in your MCP client, since `confirm_ai_spend: true` is an assistant-side guardrail rather than a hard security barrier.

## Connect a client (Docker Compose)

For a single-user self-hosted setup, the server can run inside the existing `web` container (read-only by default; append `--allow-writes` to enable writes):

```bash
claude mcp add job-radar -- docker compose --project-directory /path/to/job-radar exec -T web job-radar mcp --user you@example.com
```

```bash
codex mcp add job-radar -- docker compose --project-directory /path/to/job-radar exec -T web job-radar mcp --user you@example.com
```

To allow the assistant to save decisions, notes, tracking updates, and runs, add `--allow-writes` at the end of the command. Other clients take the same command and arguments in their stdio server configuration. Keep `-T`: the protocol needs a plain pipe, not a terminal.

Note that `exec -T web` shares the `web` container's RAM, CPU and process limits (and disconnects when `web` restarts during updates). On a busy multi-user host serving many web users, run an isolated ephemeral container instead so MCP sessions do not compete with `web`:

```bash
docker compose --project-directory /path/to/job-radar run --rm -i --no-deps --entrypoint job-radar web mcp --user you@example.com
```

Then ask, for example: *"Go through my new AI matches, summarise each in two lines and mark the ones without on-call as Want to Apply"*, *"I applied to the Nimbus platform lead role today — track it and remind me to follow up on Friday"* or *"Which tracked applications have no update in two weeks?"*

## Remote access (preview)

Hosted users cannot run stdio, so remote MCP is being added over Streamable HTTP with OAuth ([ADR 0133](adr/0133-remote-mcp-oauth-and-prompt-injection-containment.md)). The first part is available behind `JOB_RADAR_REMOTE_MCP=true` (HTTPS public origin and Secure cookies required):

- Job Radar acts as its own OAuth 2.1 authorization server under `/oauth` (metadata at `/.well-known/oauth-authorization-server/oauth`), with dynamic client registration, PKCE, hashed single-use codes and rotating refresh tokens bound to `<origin>/mcp`.
- Assistants send users to a consent page that shows the self-declared client name as unverified and asks separately for **read**, **write** (decisions, notes, Tracking) and **run** (AI spend) access; write and run need a recent sign-in.
- **Account → Connected apps** lists connections with their access and last use and revokes them; changing or resetting the password, disabling or deleting the account revokes every connection. Administrators can stop new assistant registrations under **Administration → Assistant registration**.

The `/mcp` endpoint itself, with server-side scope enforcement and prompt-injection containment, follows in the next release.

## Without Docker

From a source checkout, point `--db` at your database (global options go before the subcommand):

```bash
uv run job-radar --db data/job-radar.sqlite3 mcp --user you@example.com
```

The command refuses a missing database and inactive, pending or disabled accounts. Design notes: [ADR 0131](adr/0131-read-only-local-mcp-server.md) (server and read tools) and [ADR 0132](adr/0132-mcp-write-tools-through-dashboard-guards.md) (write tools).
