# 0095: Managed Telegram bot lifecycle and one-click chat activation

- Status: Accepted
- Date: 2026-11-21

## Context

Users entering a BotFather token on **Connections & budget → Connections** saw a green **Key checked** badge, then opened their bot in Telegram expecting `/help`, `/track`, a confirmation message, and pipeline notifications to work immediately. In practice, three disconnects made the bot appear broken:

1. Saving a Telegram token left the bot completely dormant (`bot.enabled_accounts()` ignored accounts without an active link or controller ID), and the Connections card showed no status or button to link the chat (which was buried five tabs away under **Telegram**).
2. Completing `/start <code>` left `settings.telegram_enabled = False`, so pipeline runs still sent zero Telegram notifications until the user separately visited a third tab (**Notifications**).
3. `bot.poll_bot()` called `setMyCommands` only when `initialized == 0` (leaving Telegram's `/` command menu stale after new commands like `/track` were added), and non-HTTPS localhost dev origins sent invalid `inline_keyboard` URL buttons that Telegram rejected with HTTP 400.

Telegram's Bot API does not expose the owner's `chat_id` from a bot token and forbids bots from initiating a conversation before the user taps **Start**; a single-use hashed deep link (`https://t.me/<bot>?start=<code>`) remains necessary to prevent strangers from claiming another user's bot.

## Decision

1. **Token save → automatic verification & immediate one-click Start handoff**:
   - Saving a new Telegram bot token (`POST /connections/credentials/telegram`) runs the free, read-only `getMe` check (`connections.check('telegram', ...)`), stores `connection_checks`, and when valid creates the 10-minute hashed `telegram_links` nonce immediately — activating the background listener right away and rendering the one-click **Open Telegram and press Start ↗** page.
   - Invalid or unreachable tokens record their status and redirect back to `/connections?section=keys` with the clear status badge. Saving OpenRouter or freehire credentials makes no outbound requests.
2. **Visible lifecycle status on the Connections card**:
   - `/connections?section=keys` displays the live Telegram chat status directly on the Telegram card: a prominent **Connect Telegram chat** action when a token is saved but unlinked, a waiting notice when a link is pending, or the connected command/notification summary once linked.
3. **Pressing Start activates commands and pipeline notifications together**:
   - Accepting `/start <code>` binds `telegram_chat` and `telegram_command_user`, enables `telegram_commands_enabled = True` **and** `telegram_enabled = True`, and sends the immediate confirmation message in Telegram listing `/run`, `/track`, `/links`, `/history`, `/help` and confirming pipeline run notifications are active (still toggleable anytime under **Notifications**).
4. **Listener lifecycle hardening**:
   - Refresh `setMyCommands` once per listener startup (`synced_commands` set in `bot.listen()`) so newly added commands like `/track` and `/cancel` propagate to already-initialized bots.
   - Omit non-HTTPS URL buttons in `reply_markup` on localhost development origins so dev replies are never rejected by Telegram.
   - Log only safe exception class names (`type(exc).__name__`, never URLs or tokens) if the listener thread restarts after an unexpected failure, and include `/track` in Telegram status and checkbox labels.

## Consequences

- Connecting a Telegram bot is now a single guided step from pasting the BotFather token to tapping **Start** in Telegram, after which the confirmation message, bot commands, and pipeline run digests all work automatically.
- Existing multi-tenant isolation, single-use hashed link nonces, and explicit opt-out controls under **Notifications** remain intact.
