# 0096: Modal re-authentication for high-impact actions only

- Status: Accepted
- Date: 2026-11-21

## Context

`sessions.RECENT_AUTH` (15 minutes) previously rendered inline `Confirm current password` inputs (or `Confirm with Google →` links for Google-only accounts) across routine Connections tabs, session-revocation controls, and every row of Administration/Operations. On persistent sessions this created visual clutter (up to three password boxes on a single Telegram card) and friction on low-risk operations like checking a key, linking Telegram, tuning AI budgets/schedules, or signing out another device.

## Decision

1. **Limit `recent_auth` strictly to high-impact security, account, credential, and admin actions**:
   - **Keep `recent_auth` on**: saving/deleting encrypted credentials (`POST /connections/credentials/{kind}`), permanent account deletion (`POST /account/delete`), adding a password to a Google-only account (`POST /account/password`), linking/unlinking Google (`POST /auth/google/start` link, `POST /account/google/unlink`), and all `/admin/*` mutations.
   - **Remove `recent_auth` from**: `POST /connections/check/{kind}`, `POST /connections/telegram/link`, `POST /connections/ai`, `POST /connections/schedule`, `POST /connections/telegram`, and `POST /account/sessions/revoke`. All remain protected by authenticated sessions, CSRF, origin checks, and owner scoping.
2. **Present re-authentication in an on-demand modal popup (`<dialog id="reauth-dialog">`) instead of inline fields**:
   - Normal page renders omit inline `current_password` inputs and `Confirm with Google →` buttons completely; high-impact forms carry `data-recent-auth` only when `recent_auth_needed` is true.
   - In enhanced browsers (`app.js`), submitting a `[data-recent-auth]` form opens `#reauth-dialog`:
     - Password users confirm their password in the modal (dual password + Google users also get a subtle *"Or confirm with Google →"* link inside the modal); confirming injects `current_password` and preserves the clicked submitter's `name`/`value`, then submits the original form without losing drafts or prompting `window.confirm` twice.
     - Google-only users see a clean *"Confirm with Google"* popup with **Continue with Google →**.
     - Closing/cancelling clears the modal password input immediately.
   - Progressive no-JS fallback stays intact: submitting without JS returns HTTP `428` (`reauth_prompt=True`), revealing the inline fallback input or Google confirm link on the re-displayed page.

## Consequences

- Routine Connections and session-management controls work immediately with zero password clutter.
- High-impact account, credential, and admin actions keep full step-up re-authentication for both password and Google accounts while keeping normal menus clean.
