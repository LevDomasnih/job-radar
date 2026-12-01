# 0125: Unified notifications setup and iOS/Android mobile bar stability

- Status: Accepted
- Date: 2026-12-01
- Refines mobile header/bottom-bar anchoring in [0124](0124-mobile-navigation-and-responsive-polish.md) and notification setup ergonomics in [0083](0083-explicit-execution-choice-and-setup-ready-start.md) and [0121](0121-shared-admin-telegram-bot-and-branding.md).

## Context

1. **Notifications onboarding & Connectors duplication:** New users saw Notifications silently pre-checked inside Overview's collapsed "Ready settings" disclosure, while actual notification and Telegram controls were split across three overlapping Connectors tabs (`Connections`, `Notifications`, `Telegram`) and showed an unavailable Email checkbox even when operator SMTP was unconfigured.
2. **Mobile bars in iOS 26 Safari / Telegram in-app browser & Android Chrome:** Without `viewport-fit=cover` and edge bleed masks, iOS 26's floating Liquid Glass top/bottom pills in Telegram's `SFSafariViewController` exposed scrolled page content above the sticky top bar and below the fixed bottom tab bar; `position: sticky` lagged on fast momentum scroll; and focusing a text field on iOS/Android floated the fixed bottom tab bar over the virtual keyboard.

## Decision

1. **Explicit single-row Notifications onboarding (`Settings.notifications_configured`):**
   - Add `notifications_configured: bool = False` on `Settings` (excluded from `evaluation_config()` so it never invalidates AI caches). Existing accounts with any enabled channel or prior `app_runs` remain automatically satisfied so live schedules are unaffected.
   - Surface a dedicated **Notifications** section in Overview's **Finish setting up Job Radar** checklist with strictly **one** row (`Choose how to get notified` → `/connections?section=notifications`), blocking `Run pipeline` until confirmed once (matching `Choose how to run`). All channels default off; one click (`Save · keep website only`) confirms website-only mode, and linking Telegram via `/start` marks `notifications_configured = True` atomically.
2. **Streamlined two-tab Connectors (`API keys` + `Notifications`):**
   - Consolidate all notification and Telegram controls into `/connections?section=notifications`, leaving `/connections?section=keys` dedicated to OpenRouter and optional freehire API keys. Legacy `GET /connections?section=telegram` redirects `302` to `/connections?section=notifications#telegram`.
   - Show **Email digest** only when operator SMTP is configured (`mail_state.status == 'ready'`, or if already enabled by the user).
   - Show **Job Radar Telegram bot** only when an administrator has configured the shared bot.
   - Keep **Set up your own Telegram bot** collapsed under `Advanced` when the shared bot is active, or shown directly when no shared bot is configured or the user is in custom mode.
3. **Unified iOS/Android mobile bar stability:**
   - Add `viewport-fit=cover` and `theme-color: #0b0b0b` to `base.html`.
   - Switch mobile `.enhanced .sidebar` (`<= 800px`) from `position: sticky` to `position: fixed; inset: 0 0 auto 0` (transform-free so fixed descendants stay viewport-anchored) with dynamic `ResizeObserver`-synced `--mobile-bar-height` top padding and `scroll-padding-top`.
   - Add solid `#0b0b0b` `160px` upward (`::before` on `.sidebar`) and downward (`::after` on `.primary-navigation`) bleed skirts and GPU-composite `.primary-navigation` (`transform: translate3d(0, 0, 0)`).
   - Toggle `body.keyboard-open` in `app.js` when editing text inputs on coarse-pointer devices or when `visualViewport` shrinks for the virtual keyboard, hiding `.primary-navigation` and dropping sticky `.form-footer` bars to `env(safe-area-inset-bottom)`.
4. **First-login `/how-it-works` landing & guide polish (`018_first_signin_guide.sql`):**
   - Add `workspace_state.first_signin_seen` (default `0`, backfilled to `1` for existing signed-in/active/initialized users) and claim it atomically via `sessions.claim_first_signin` during `session_response`.
   - Redirect brand-new unconfigured users (first-ever sign-in with default `/overview` destination, no CV, and no initialized search) to `/how-it-works` once; every subsequent sign-in and every explicit `?next=` deep link goes straight to its destination.
   - Move the `Go to Overview →` primary CTA on `/how-it-works` from `.page-heading` to the bottom (`.guide-cta`, with setup checklist hint when incomplete), align all 6 cards with the current Overview checklist (including Notifications and explicit Automatic confirmation on Overview), and route action-oriented empty/incomplete profile links in Inbox, search generation, and Telegram `/run` directly to `/overview` or `/preferences/target-role`.

## Consequences

- Every new user explicitly discovers available Email and 1-click Telegram channels (or confirms website-only in one click) from one Overview entry point, with zero dead channel options and zero duplicated Connectors tabs.
- Mobile bars stay anchored without background bleed behind iOS 26 Telegram floating chrome or awkward floating tab bars above virtual keyboards, while preserving native window scrolling, pull-to-refresh, and auto-collapsing browser toolbars on iOS Safari, Telegram, and Android Chrome.
