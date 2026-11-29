# 0121: Admin-managed shared Telegram bot with website branding and optional BYO bots

- Status: Accepted
- Date: 2026-11-29

## Context

Previously, every Job Radar user had to create their own Telegram bot via `@BotFather`, copy the bot token into Connectors, and link their private chat. Only a small fraction of advanced users want to create and maintain their own Telegram bot; most users simply want to open a bot from the website, press **Start**, and immediately receive digests and use private commands (`/run`, `/track`, `/history`, `/links`, `/help`).

At the same time, sharing a single deployment-level Telegram bot across multiple tenants introduces specific isolation and operational hazards that do not exist when each user owns an isolated bot:

1. Manual `telegram_chat` / negative group ID entry on a shared bot would let one user target another user's private chat or a shared group.
2. Rotating a shared bot token in `@BotFather` would break all linked accounts if bindings were permanently tied only to `sha256(token)` without migrating on matching numeric `bot_id`.
3. Per-user delivery errors (`403` blocked) vs global token errors (`401` revoked) and Telegram global rate limits (`429 Retry-After`) must be separated cleanly so one user never degrades another's health or falsely invalidates credentials.
4. Administrators should be able to configure the shared bot's display name, short description, description, and profile photo/icon (including a built-in default Job Radar black-circle icon) directly from the website without editing tokens on the host.

## Decision

1. **Deployment-level encrypted secret storage (`016_shared_telegram_bot.sql`)**:
   - Add `app_secrets(kind, ciphertext, updated_at)` encrypted with `Vault.encrypt_app()` using a dedicated `__app__` owner scope (distinct from tenant `user_secrets` so user ciphertexts can never be replayed as deployment secrets and deleting/disabling an admin account never disrupts the shared bot).
   - Include `app_secrets` in both web and worker missing-master-key startup guards.
   - Store non-secret operational metadata (`bot_id`, `username`, check status, webhook flag, display name, descriptions, icon source) in `app_settings`.
2. **Primary shared bot with optional BYO bot fallback**:
   - Add `Settings.telegram_mode: Literal["managed", "custom"] | None = None` (excluded from `evaluation_config()` so it never invalidates AI caches).
   - When `telegram_mode` is unset (`None`), existing accounts with a personal `user_secrets('telegram')` token remain seamlessly on `"custom"`; accounts without a personal token default to `"managed"` whenever a shared bot is configured.
   - Users on `"managed"` connect via one click (**Connect Telegram** → single-use hashed 10-minute `https://t.me/<bot>?start=<code>` deep link) and can disconnect or switch to **Advanced: use your own Telegram bot** anytime. Switching modes atomically clears prior chat bindings, links, track drafts, and command accounts.
3. **Strict multi-tenant safety on the shared bot**:
   - Manual `telegram_chat` / `telegram_command_user` overrides and negative group chat IDs are forbidden on `"managed"` (rejected with HTTP `400` on POST, hidden in UI, and blocked as defense-in-depth in `send_delivery` and `admin_notifications`). Group digests remain available in BYO `"custom"` mode.
   - Private `/start <code>` linking enforces 1-to-1 binding across both command-enabled and notification-only managed accounts on the shared bot. Unauthorized/stranger updates continue to be silently ignored.
   - Rotating the token for the same numeric `bot_id` atomically migrates `telegram_bot_state`, `telegram_command_accounts`, `telegram_links`, and `telegram_track_drafts` without unlinking users. Switching to a different `bot_id` or removing the shared bot cleanly disconnects managed accounts while leaving BYO accounts untouched.
   - `send_delivery` honors definite HTTP `429 Retry-After` (up to 5s, max 2 retries per page) and marks shared-bot `401` failures against shared bot status/telemetry rather than per-user `connection_checks`.
4. **Admin Telegram bot management & default icon (`/admin?view=telegram`)**:
   - Add **Administration → Telegram bot** (`admin_telegram_routes.py`, `admin_telegram.html`), guarded by admin auth, CSRF/origin, recent auth, and `admin_operation_events` auditing.
   - Ship the built-in 640×640 Job Radar black-circle icon ([bot-icon-default.jpg](../../src/job_radar/web/static/bot-icon-default.jpg)) and allow applying it by default on initial save, reapplying it in one click, uploading a validated custom JPEG (pure-Python JPEG header/dimension validation, 160–4096 px, ≤ 2 MB, via Telegram Bot API `setMyProfilePhoto`), or removing it (`removeMyProfilePhoto`).
   - Allow editing display name (`setMyName`), short description (`setMyShortDescription`), and description (`setMyDescription`), with one-click Job Radar defaults. Bot creation, `@username`, empty-chat description banner picture, and `/setjoingroups` remain one-time `@BotFather` settings.

## Consequences

- Regular users can connect Telegram in one click without visiting `@BotFather` or handling bot tokens, while power users retain full BYO bot support (including group chat digests).
- Administrators manage the shared bot token, health check, icon, name, and descriptions directly in `/admin?view=telegram` with no extra image-processing dependencies.
- Tenant isolation, private-chat-only command/digest safety, and existing BYO bot accounts remain fully preserved.
