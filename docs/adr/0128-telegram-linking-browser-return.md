# 0128: Return the linking browser tab to Notifications

- Status: Accepted
- Date: 2026-12-01
- Refines the Telegram linking flow in [0095](0095-managed-telegram-bot-lifecycle.md), [0121](0121-shared-admin-telegram-bot-and-branding.md), and [0127](0127-coherent-notification-channel-settings.md).

## Context

Telegram opens separately from the verified bot linking page. Completing `/start` binds the account, but the original browser tab previously remained on the linking instructions. Users had to select Back to Notifications or the bot's Notifications link manually.

## Decision

- Both the shared-bot link action and a successfully verified personal-bot token render a linking page with a bounded status check. Successful binding replaces that tab's linking page with `/connections?section=notifications#telegram`, where the persisted connection appears as Connected.
- Poll the authenticated, read-only `/connections/telegram/link-status` endpoint every two seconds while visible, with a ten-second request deadline, transient-failure backoff up to fifteen seconds, and an overall window matching the link's ten-minute expiry. Pause requests while hidden, check immediately on visibility/focus return, and stop on departure, expired/replaced/cancelled/conflicting links, or invalid/changed sessions. Ignore late responses after the linking view has been replaced.
- Send only the link nonce's SHA-256 hash and an opaque fingerprint of the account's preceding completed `/start` in request headers. Keep the nonce in the Telegram Start link only; status responses contain the authenticated owner and a fixed state, never chat IDs, bot tokens, reply payloads or proof values. Every read uses the current session owner under a read snapshot, with `Cache-Control: no-store`; refresh requests do not renew sessions.
- Detect success from a new durable `telegram_command_updates` link event plus the current bot/controller binding and enabled commands. An existing chat alone is insufficient during relinking; cancelling a new request must not masquerade as a newly completed binding. Reuse existing persisted records without a migration or any repeated Telegram send/API call.
- Keep Back to Notifications as a normal link and provide manual return guidance without JavaScript. Retain the bot confirmation's Notifications link. The browser tab can navigate when active, but cannot force Telegram to switch applications or focus an existing browser tab.

## Consequences

Users return to the new Notifications layout automatically after `/start`, including when they switch back from a mobile Telegram app. Failures leave explicit recovery guidance and a manual return path. Status checks never activate notifications, mutate link state, start paid work or replay messages.
