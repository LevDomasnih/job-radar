# Auth, security, accounts and administration

Read this guide before changing authentication, sessions, Google OAuth, password recovery, account erasure, encrypted secrets, request bounds, `.env` dev bootstrap, or admin operations.

## Key modules

- `src/job_radar/platform/security.py` — Argon2 passwords, token digests, tenant/purpose-bound Fernet credentials.
- `src/job_radar/platform/accounts.py` — administrator admission, private first-admin bootstrap, deliberate identity linking.
- `src/job_radar/platform/email_verification.py` — email-first ownership proofs, encrypted delivery payloads, atomic password setup.
- `src/job_radar/platform/google_auth.py` — optional Google authorization-code identity, PKCE/state/nonce, bounded JWT/JWK verification.
- `src/job_radar/platform/sessions.py` — logical browser devices, idle/absolute limits, hashed token rotation, family revocation.
- `src/job_radar/platform/password_recovery.py` — hashed single-use mailbox recovery, encrypted bounded outbox, session revocation.
- `src/job_radar/platform/account_deletion.py` — immediate stop and exclusive-worker private-data erasure after senders drain.
- `src/job_radar/platform/operations.py` — admin-only operational aggregates, persistent schedule holds, cancellation, audit records.
- `src/job_radar/platform/telemetry.py`, `diagnostics.py` — sanitized rotating JSONL logs, bounded `system_events`, read-only health snapshots (`job-radar diagnose`, `/admin?view=health`) and email-only admin alerts.
- `src/job_radar/platform/development.py` — opt-in `.env` test-account bootstrap.
- `src/job_radar/web/requests.py`, `rate_limit.py`, `auth_routes.py`, `login_routes.py`, `account_routes.py` — bounded synchronous form/password admission, bounded in-memory per-IP/per-user HTTP rate limiting, and auth routes.

## Registration, verification and admission

- Every dashboard mutation requires CSRF and an allowed origin. Disable API docs and access logs that could expose secret URLs. Use `Secure` cookies and configured `Host`/public-origin values behind public HTTPS.
- Enforce actual streamed byte/time form bounds, field counts, bounded password admission (`web/requests.py`), and bounded in-memory sliding-window HTTP rate limits (`web/rate_limit.py`: per-IP anonymous/aggregate limits, per-user GET/POST limits, and tighter caps on `/exports/*`, `POST /runs`, and CV uploads; skips `/static/*` and `/healthz`; returns `429` + `Retry-After` with zero SQLite writes on normal traffic and capped SQLite telemetry persistence per window).
- Email-first registration ([0034](../adr/0034-email-first-registration-and-verification.md)): accepts email only and creates an inactive pending account. Read-only `GET /verify-email` transfers the proof into a `Secure`/`HttpOnly`/`SameSite=Lax`, path-scoped 30-minute cookie and redirects to clean `/register/complete`. `POST` with anonymous CSRF sets the owner-chosen password and verifies email atomically, invalidating all proofs and preclaimed credentials/sessions/Google links. Verification alone grants no session or access.
- Hash verification tokens for lookup; encrypt outgoing delivery payloads until delivery, then erase them on terminal or uncertain outcomes. Keep bearer URLs out of logs, referrers and HTML.
- Resend cooldown is 60 seconds, bounded to 5 intents/account/day, with duplicate suppression for queued/in-flight mail and IP/global limits.
- Registration admission ([0028](../adr/0028-open-signup-and-approval-email.md)): configurable via `JOB_RADAR_REQUIRE_ADMIN_APPROVAL` (default `true`, failing closed on unknown values) and runtime-overridable by an admin in `/admin` (`POST /admin/registration-policy` stored in `app_settings`, requiring recent auth). When approval is required, all normal signups — including Google — wait in `pending` for individual or bulk (`POST /admin/approve-all-pending`) admin approval. When disabled, newly completed verified email signups and authoritative Google signups activate immediately, while disabled and existing pending accounts remain unaffected. Approval/re-enabling requires verified email plus a password or Google identity; unverified disabled accounts may only reopen signup. Never reactivate disabled accounts during sign-in. Ordinary invitations are removed ([0068](../adr/0068-prelaunch-current-contract-and-schema.md)).
- Approval/enabling and the unique `approval_emails` intent commit together; disabling cancels queued notices. See [installation.md](../installation.md).
- First administrator setup uses a hashed one-time invitation before any administrator exists; pending registrations cannot block it. Write its URL to a new private file, never logs or Git. Only this private operator proof bypasses normal approval (Google also requires its explicit bearer token). `POST /join/{token}` is rate-limited and served with `Referrer-Policy: no-referrer`.
- User timezone (`Settings.timezone`, default `Europe/Berlin`, validated against IANA `zoneinfo.available_timezones()`): derived progressively from the browser on registration (`/register`, `/register/complete`, `/join/{token}`, `/auth/google/start`), editable under `Account` (`POST /account/timezone`), used for application dates/follow-ups and excluded from `evaluation_config()` so changes never invalidate AI caches.

## Optional Google identity

- Uses operator `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` on `web` only (never `worker`), a fixed origin and `openid email` scopes ([0027](../adr/0027-google-sign-in-and-account-approval.md), [installation.md](../installation.md)).
- Keep ID/access/refresh tokens out of storage and logs; encrypt transient PKCE verifiers and hash browser/state/nonce proofs. Preserve CSRF, no redirects, total time/size bounds, RS256 issuer/audience/nonce validation, email authority checks and stable subject identity.
- Only authoritative new Google email claims skip mailbox verification; other unlinked claims enter email/password signup without implicit Google binding. Public signup cannot grant admin, activate by matching an email, or access private routes; status transitions and admission are transactional.
- Existing verified password accounts may sign in directly with a previously unbound Google subject only with authoritative matching Google email proof, preserved workspace/password/admission and no competing subject ([0044](../adr/0044-google-sign-in-for-password-accounts.md)). Other established password accounts must connect Google explicitly after recent authentication.

## Sessions and recent authentication

- Trusted sessions: 30-day idle / 90-day absolute limits; shared devices: browser-session cookies with 12-hour idle / 1-day absolute limits ([0025](../adr/0025-persistent-sessions-and-account-setup.md)).
- Logical devices own hashed tokens rotating daily with a 60-second previous-token grace. Serialize renewal and revocation; never renew previous tokens or resurrect revoked families. Routine activity writes throttle to once per 300s (`ACTIVITY_TOUCH_INTERVAL`); progress, prefetch, `/healthz`, and static requests skip renewal/lookup writes; expired sessions and `login_attempts` are pruned periodically by the worker ([0123](../adr/0123-prepublication-hardening-and-sqlite-scaling.md)).
- Password change (`POST /account/password`, rate-limited at 5 failures/15m per user), reset or disabling revokes affected tokens/devices and pending `oauth_transactions`.
- High-impact security changes (saving/removing credentials, account deletion, adding a password on Google-only accounts, linking/unlinking Google, and admin actions) require authentication within 15 minutes (`RECENT_AUTH`), presented via an on-demand `<dialog id="reauth-dialog">` popup (password confirmation or Google round trip, with HTTP `428` inline fallback when JS is off — [0096](../adr/0096-modal-reauth-for-sensitive-actions.md)). Scope `password_slot()` narrowly around Argon2id/re-auth (never across external HTTP calls). Routine Connections settings, key checks, Telegram linking (throttled per user) and device sign-out do not require step-up re-auth.

## Remote MCP authorization server

- `platform/mcp_oauth.py`, `web/mcp_oauth_routes.py` ([0133](../adr/0133-remote-mcp-oauth-and-prompt-injection-containment.md)): installed only with `JOB_RADAR_REMOTE_MCP=true`, which requires an `https://` public origin and Secure cookies. SDK authorization-server routes are re-rooted under `/oauth` (signup keeps `/register`); metadata lives at `/.well-known/oauth-authorization-server/oauth`.
- Open DCR with exact public `https://` or loopback `http://` redirect URIs (no fragments, userinfo or non-public IP literals), a cap on clients without a grant, 24-hour pruning and an admin kill switch (`app_settings.mcp_oauth_registration`, `POST /admin/mcp-registration` with recent auth). Confidential client secrets are an HMAC of the client id under a master-key HKDF subkey and are never stored.
- Pending requests (10 minutes), codes (5 minutes, single use, PKCE S256) and access/refresh tokens (1 hour / 30 days, rotating; reuse revokes the grant) are stored as digests and bound to `<origin>/mcp`. Every token use re-checks the grant, `active=1` and `approval_status='approved'`; `last_used_at` writes are throttled to 300 s.
- Consent (`/oauth/consent`) reuses dashboard sessions with CSRF/origin checks, shows the client name as unverified, and requires `RECENT_AUTH` for `write`/`run`. Only that page widens CSP `form-action` to the request's validated redirect origin; all `/oauth/*` responses use `Referrer-Policy: no-referrer`.
- Remote `/mcp` (`agent_mcp/remote.py`, mounted in `web/mcp_oauth_routes.py`): stateless JSON Streamable HTTP (256 KiB bodies) behind the SDK bearer middleware with `resource_server_url=<origin>/mcp`; protected-resource metadata at `/.well-known/oauth-protected-resource/mcp`; the session manager runs in the app lifespan. The account and scopes come only from the request's grant token: `tools/list` and `remote.call()` both filter by scope, every call re-checks the grant and its scopes, reads use `Store(readonly=True)`, writes run in one transaction with per-grant limits (30/10 min and 120/24 h writes, 1/10 min and 6/24 h runs) backed by content-free `mcp_oauth_grant_events` (30-day retention, with `limited`/`rejected` rows and `http.rate_limit` telemetry capped per grant per 15 min). Posting-derived strings are returned only under `untrusted` after removing control/format/private-use characters; descriptions are opt-in and capped at 12,000 characters. Verified `/mcp` grants are rate-limited per grant with a per-IP ceiling; unauthenticated or invalid-bearer `/mcp` requests keep the anonymous per-IP limit.
- Grants are deleted with sessions on password change/reset, admin disabling/approval resets, CLI reset, invitation reclaim and erasure; Connected apps revokes one grant. The worker prunes expired requests/codes/tokens and unused clients. `/oauth/register` and `/oauth/token`/`/oauth/revoke` have strict per-IP limits.

## Password recovery

- Only for active, approved, verified password accounts ([user-guide.md](../user-guide.md)).
- Use uniform responses, throttles, encrypted bounded outbox, hashed 30-minute/password-version-bound tokens, scanner-safe clean-URL proof cookies and CSRF/origin-checked single-use `POST`.
- Recheck admission and password hash under a write lock; invalidate other proofs and revoke sessions/linked OAuth state; never auto-login, admit or reactivate.
- Explicit recovery bypasses automatic-mail opt-out but still includes an unsubscribe action. Reset ciphertext participates in missing-key guards and uncertain-mail recovery.

## Account erasure

- Requires recent auth plus email confirmation, and protects the last active administrator.
- Immediately stops admission, schedules and queued work; pending erasure cannot be re-enabled by an admin.
- Only the exclusive worker purges private data, between runs, after mail and bot senders drain. Hold the shared mail-send lock while purging (including proofs invalidated during SMTP), and serialize Telegram synchronization with access rechecks.
- Validate all private FK deletions atomically (including `user_cvs`, `company_notes`, personal discovery/presets/audits, applications and exports); preserve other tenants, shared public vacancies and operator snapshots. See [schema-inventory.md](../schema-inventory.md).

## Credentials, master key and dev bootstrap

- Dashboard credentials are write-only, stored encrypted with authenticated owner/purpose binding (`user_secrets` per tenant, `app_secrets` with `__app__` scope for deployment-level credentials such as the shared Telegram bot; both participate in startup missing-master-key guards). OpenRouter keys remain unverified until an explicit bounded metadata check (`platform/connections.py`), which never generates text or sends messages; saving a Telegram bot token immediately runs the free read-only `getMe` check and opens the single-use Start linking flow ([0095](../adr/0095-managed-telegram-bot-lifecycle.md), [0121](../adr/0121-shared-admin-telegram-bot-and-branding.md)).
- Keep `data/master.key` persistent, mode `0600` and out of Git/images/logs; publish complete private master keys atomically without replacing existing keys ([0069](../adr/0069-current-results-and-recoverable-briefs.md)). Back up `master.key` with the SQLite database. Database encryption does not protect against a full VM/key compromise.
- Development `.env` credentials are imported only by the opt-in bootstrap tools container/CLI (`platform/development.py`), never normal startup or production ([development-credentials.md](../development-credentials.md)). Require private development mode, `.development` DB/key paths, mode `0600`, ownership mapping and no active work; never overwrite/adopt normal users, source `.env` as shell code or pass `TEST_*` credentials into normal services.

## Administrator operations

- Administrators manage accounts/shared identity and may view bounded per-user operational aggregates (counts, reported charges kept separate from unconfirmed reservations, tokens, schedule/current-run metadata) — never another user's private workspace, prompts, job content, tracking stages/outcomes or credentials ([0040](../adr/0040-admin-operations-and-cooperative-stop.md)).
- Admin schedule holds are separate from user opt-in and survive user saves and account re-enabling; releasing a hold preserves manual-only mode or restarts after one interval.
- Admin mutations require admin + CSRF/origin + recent auth, exact owner/state checks and same-transaction audit (`admin_operation_events`). Disabling an account requests running cancellation and pauses automation atomically.
- System health & telemetry ([0118](../adr/0118-system-health-telemetry-and-admin-alerts.md), [0130](../adr/0130-web-memory-headroom-and-abuse-alert-tuning.md)): `GET /admin?view=health` and `job-radar diagnose` expose operator-only heartbeats, outbox counts, failure-code rollups, active alerts (including `security_abuse_spike` for authenticated abuse `>= 15` one account / `>= 25` signed-in blocks or distributed multi-IP bursts `>= 3` IPs and `>= 60` blocks in 15m, so single-IP anonymous scanners stay visible without paging) and sanitized events (`user_hash` only, route templates, frame-only tracebacks), while Admin Operations shows per-account 24h rate-limited/blocked counts alongside the one-click disable control. Never log secrets, bearer URLs, emails, CV text or raw upstream exception text. Normal `GET` requests remain SQLite write-free; legacy browser icon probes (`/favicon.ico`, `/apple-touch-icon*.png`) skip session lookup and return cached `404`s.
