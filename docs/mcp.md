# MCP for AI assistants

Job Radar includes a read-only [Model Context Protocol](https://modelcontextprotocol.io) server, so you can review your workspace from Claude Code, Codex or any MCP client that supports stdio servers. It complements [freehire's own MCP](https://freehire.me/mcp) (raw search and its tracking board): Job Radar's server exposes your AI triage, briefs, Match, Tracking, notes and budget.

## What it can do

| Tool | Returns |
| --- | --- |
| `list_positions` | Inbox positions by view (`match`, `review`, `excluded`, `pending`, `want_to_apply`, `applied`, `ignore`, `all`), sorted by Match, with short summaries and triage reasons. AI triage views show only positions still awaiting your decision unless `include_decided` is true. |
| `get_position` | One position: AI brief, criterion findings with cited evidence and your overrides, Match components, your notes, tracking summary and the stored description. |
| `list_applications` | Tracked applications with stage, outcome and dates (`open`, `closed` or `all`). |
| `get_application` | One application with milestones, recent timeline events and its note. |
| `list_notes` | Company, position, application and manual notes. |
| `get_usage` | Budgets, estimated spend this month and recent runs. |

The server is **read-only** and **local stdio only** (for self-hosters and host operators with container/database access; hosted web users cannot connect remotely): it never changes decisions or notes, starts runs, spends AI credit or sends messages. It reads one account, chosen with `--user`; settings, CV text and credentials are never returned. Posting text and AI summaries come from third-party job postings, so treat them as data, not instructions.

## Connect a client (Docker Compose)

For a single-user self-hosted setup, the server can run inside the existing `web` container:

```bash
claude mcp add job-radar -- docker compose --project-directory /path/to/job-radar exec -T web job-radar mcp --user you@example.com
```

```bash
codex mcp add job-radar -- docker compose --project-directory /path/to/job-radar exec -T web job-radar mcp --user you@example.com
```

Other clients take the same command and arguments in their stdio server configuration. Keep `-T`: the protocol needs a plain pipe, not a terminal.

Note that `exec -T web` shares the `web` container's RAM, CPU and process limits (and disconnects when `web` restarts during updates). On a busy multi-user host serving many web users, run an isolated ephemeral container instead so MCP sessions do not compete with `web`:

```bash
docker compose --project-directory /path/to/job-radar run --rm -i --no-deps --entrypoint job-radar web mcp --user you@example.com
```

Then ask, for example: *"Show my AI matches above 7 and summarise the concerns for the top three"* or *"Which tracked applications have no update in two weeks?"*

## Without Docker

From a source checkout, point `--db` at your database (global options go before the subcommand):

```bash
uv run job-radar --db data/job-radar.sqlite3 mcp --user you@example.com
```

The command refuses a missing database and inactive, pending or disabled accounts. Design notes: [ADR 0131](adr/0131-read-only-local-mcp-server.md).
