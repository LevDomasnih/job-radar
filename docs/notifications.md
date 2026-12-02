# Notifications & Telegram

Email and Telegram notifications are optional and configured independently per account.

## Email digests

1. Requires operator `SMTP_*` configured on the server (see [installation.md](installation.md)) and a verified sign-in email.
2. Enable **Email** under **Connectors → Notifications** (`/connections?section=notifications`) and choose your minimum match score, max jobs per digest, and whether to include `Needs human review`.
3. Digests send new qualifying undecided matches (never `AI mismatch` or stale evaluations) and include a no-login unsubscribe link (opens a confirmation page with an **Unsubscribe** button). Failed runs send at most one actionable alert email per 7 days.

## Telegram setup

### Shared Job Radar bot (recommended)

1. An administrator creates one bot via `@BotFather` (recommended: disable **Allow Groups** via `/setjoingroups`) and saves its token under **Administration → Telegram bot** (`/admin?view=telegram`). From the same page, the administrator can manage the bot's display name, short/full description, and profile icon (defaulting to the black-circle Job Radar icon or a custom JPEG upload).
2. Any user opens **Connectors → Notifications** (`/connections?section=notifications`) and clicks **Connect Telegram**.
3. Job Radar generates a single-use **Start** link (valid 10 minutes). Opening it in Telegram and pressing **Start** links that private chat and enables bot commands and pipeline notifications.
4. For multi-tenant safety, the shared bot accepts private chats only — manual chat IDs and group destinations are disabled.

### Bring your own bot (optional advanced mode)

1. Expand **Advanced setup** under **Connectors → Notifications** (`/connections?section=notifications#telegram-custom`) and paste a personal `@BotFather` token (or use this mode directly when no shared bot is configured).
2. Job Radar verifies the token (`getMe`) and displays a single-use **Start** link (valid 10 minutes). Open it in Telegram and press **Start** to link your private chat.
3. Group-chat digests and manual destination IDs remain available under **Advanced: group destination or manual IDs** inside **Advanced setup** for personal bots.
4. Adjust digest filters and bot command settings in **Connectors → Notifications**.

- Scheduled runs with zero new matches and no actionable error stay silent; manual runs report `No new matches.`.
- Failed or uncertain deliveries are never auto-replayed; retry explicitly from **Runs** (`/runs?view=telegram`).

## Telegram bot commands

Once enabled in **Connectors → Notifications**, your private chat supports:

| Command | Action |
| --- | --- |
| `/run` | Queue a pipeline run (respects active-run, cooldown, and budget limits). |
| `/track` | Guided flow to record an external application into Tracking. |
| `/cancel` | Discard an in-progress `/track` draft. |
| `/links` | Quick links to Overview, Inbox, Tracking, Company notes, Runs, and Connectors. |
| `/history` | Show your last 5 runs with links to results. |
| `/settings` | View connection status or disconnect Telegram. |
| `/help` | List commands and usage. |

> Keep only one Job Radar deployment polling a given Telegram bot token.

## Admin pending-approval alerts

Administrators with a connected Telegram chat automatically receive a message when a verified signup enters **Pending approval** (opt-in, enabled by default; toggleable under **Administration → Account access**).
