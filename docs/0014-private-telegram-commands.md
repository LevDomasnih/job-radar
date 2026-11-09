# 0014: Private Telegram commands with durable polling

Status: Accepted

Date: 2026-11-09

## Context

Account owners need to launch the existing pipeline, open their workspace and inspect recent runs from Telegram. Bot tokens and assessment histories belong to individual accounts. Polling must remain responsive during collection and AI requests, without introducing another deployment process or allowing duplicate paid work after a restart.

## Decision

The `job-radar serve` web entrypoint owns an exclusive listener file lock and a background thread with an asynchronous long-poll listener and a separate SQLite connection. Distinct bots poll concurrently; accounts sharing a token share one cursor. Commands are opt-in per account under Connections & budget and default to disabled, including development bootstraps. Enable only one deployment for each bot. Worker processes, including `--once`, do not start a listener.

Accept only recent, unforwarded private message commands from the configured positive Telegram controller ID, defaulting to a positive digest chat ID. Group digest destinations require a separate private controller ID. Telegram's bot API supplies sender identity; the listener rechecks active account, current token and routing before accepting commands and sending replies. Ambiguous account routing fails closed. An account's new or changed binding rejects messages predating activation; messages older than five minutes are ignored. Group/channel commands, edited messages and forwarded commands are ignored.

`/run` creates an ordinary pipeline run using a snapshot of the account's profile and limits. It guarantees a private digest for completed evaluation runs by enabling delivery and quiet completion only in that snapshot; persistent preferences remain unchanged. One active run per account and a one-minute command cooldown prevent accidental repeated work. `/links`, `/history` (last five owned runs) and `/help` do not invoke AI. `/start` and unknown command names show help. Dashboard links retain normal authentication and ownership checks.

Migration 005 adds durable per-bot cursors, account bindings and command/reply intents. Cursor advancement, command deduplication, pipeline insertion and reply intent commit atomically. Replies checkpoint `sending` before HTTP; ambiguous replies become `uncertain` and are never automatically replayed. Restart preserves queued work and marks in-flight replies uncertain. Read-only `/history` resolves uncertainty about whether `/run` was accepted. Message bodies and tokens are not stored in the command audit; reply payloads contain private controller IDs and account-owned run links.

Register the four commands for private chats. Preserve existing webhooks and surface conflicts instead of deleting webhooks or competing with another listener. Poll failures use bounded backoff and safe error codes; the dashboard displays listener readiness. Listener cancellation and connection shutdown complete before the serving process releases its listener lock. The web container fully stops before the production deployer checks for active work, so commands cannot race that check. Pipeline execution stays in the independent worker. No public webhook, port, AI integration or additional service is required.

## Consequences

Commands work while the pipeline is busy and use existing budget reservations, evaluation caches and delivery checkpoints. Authentication remains required on every website link. Bot access does not create a website session. Development links point to the isolated development database and require private access to that deployment.

A reply can be lost after Telegram accepts it; the system favors avoiding duplicate sends and duplicate work over automatic replay. A failed collection can stop before the evaluation digest; inspect the run page or `/history` for failures. Listener readiness and webhook/polling conflicts are visible under Connections & budget. Bot tokens must not be polled simultaneously by development and production.

See [Telegram commands](telegram-commands.md), [0013: digests and run snapshots](0013-formatted-digests-and-run-snapshots.md) and the [Telegram Bot API](https://core.telegram.org/bots/api#getupdates).
