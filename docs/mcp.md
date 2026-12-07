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

## Remote access

Hosted users connect over Streamable HTTP with OAuth instead of stdio ([ADR 0133](adr/0133-remote-mcp-oauth-and-prompt-injection-containment.md)). An operator enables it with `JOB_RADAR_REMOTE_MCP=true` (HTTPS public origin and Secure cookies required). Then add the server URL in your assistant and approve access in the browser:

```bash
claude mcp add --transport http job-radar https://jobs.example.com/mcp
```

In Claude or ChatGPT, add `https://jobs.example.com/mcp` as a custom connector. Codex and other clients take the same URL in their remote/HTTP server settings.

- **Consent.** The assistant registers itself and sends you to a Job Radar consent page. Its name is self-declared and marked unverified. **Read** is always granted; **write** (decisions, notes, Tracking) and **run** (start runs that spend AI credit) are separate checkboxes and require a recent sign-in.
- **Scopes are enforced on the server.** A connection only sees and can call the tools it was granted; read-only connections open the database read-only.
- **Untrusted content stays labelled.** Every posting-derived field (titles, companies, locations, AI briefs, evidence, reasons and, on request, the posting text) is returned under an `untrusted` key, with control, zero-width and bidirectional characters removed. `get_position` omits the stored posting text unless `include_description` is true and then caps it at 12,000 characters.
- **Limits per connection.** At most 30 changes per 10 minutes and 120 per day, and one `start_run` per 10 minutes and six per day, on top of your run and monthly budgets. Hitting a limit is reported to administrators as abuse telemetry.
- **Visible and revocable.** **Account → Connected apps** lists each connection's access, last use and recent changes (tool and target only, never content) and revokes it. Changing or resetting your password, disconnecting Google, disabling or deleting the account revokes every connection. Administrators can stop new assistant registrations, switch `/mcp` to read-only or paused mode, view aggregate usage, and tune concurrency/rate/quota limits live under **Administration → Remote MCP** (`.env` `JOB_RADAR_MCP_*` sets server defaults).

## Without Docker

From a source checkout, point `--db` at your database (global options go before the subcommand):

```bash
uv run job-radar --db data/job-radar.sqlite3 mcp --user you@example.com
```

The command refuses a missing database and inactive, pending or disabled accounts. Design notes: [ADR 0131](adr/0131-read-only-local-mcp-server.md) (server and read tools) and [ADR 0132](adr/0132-mcp-write-tools-through-dashboard-guards.md) (write tools).
