# 0133: Remote MCP with built-in OAuth and prompt-injection containment

- Status: Accepted (design agreed in [#122](https://github.com/ValeriiZhyla/job-radar/issues/122); delivered in two PRs)
- Date: 2026-12-06
- Extends: [0131](0131-read-only-local-mcp-server.md), [0132](0132-mcp-write-tools-through-dashboard-guards.md), [0025](0025-persistent-sessions-and-account-setup.md), [0130](0130-web-memory-headroom-and-abuse-alert-tuning.md).

## Context

The MCP server ([0131](0131-read-only-local-mcp-server.md), [0132](0132-mcp-write-tools-through-dashboard-guards.md)) is local stdio only, so hosted users cannot connect their assistants. Remote MCP clients (Claude and ChatGPT connectors, Claude Code, Codex) speak Streamable HTTP and authenticate with OAuth 2.1 as defined by the MCP authorization spec: Protected Resource Metadata (RFC 9728), Authorization Server Metadata (RFC 8414), PKCE, resource indicators (RFC 8707) and Dynamic Client Registration (RFC 7591). The official SDK (`mcp>=2.3`) ships the authorization-server routes, bearer middleware and an `OAuthAuthorizationServerProvider` protocol; Job Radar supplies storage, login, consent and revocation.

A remote endpoint raises the stakes of prompt injection. Every posting, and every AI summary derived from one, is text written by a third party that reaches the user's assistant. An injected instruction can only do what the assistant's tools allow, so the design limits what a connection can do, makes untrusted text recognisable, bounds and records every write, and keeps everything reversible.

## Decision

### 1. Opt-in endpoint inside `web`

- `JOB_RADAR_REMOTE_MCP=true` (passed to `web` only) enables remote MCP; it is off by default and startup fails closed unless `JOB_RADAR_PUBLIC_ORIGIN` is HTTPS and Secure cookies are on.
- The existing tool set is served at `/mcp` through the SDK's `streamable_http_app` with `stateless_http=True` and `json_response=True`, mounted into the FastAPI app and sharing `app.state.baselines`; request bodies are capped at 256 KiB. No new container, port, proxy or release-script change. Stdio (`job-radar mcp`) is unchanged.

### 2. Job Radar is its own authorization server, under `/oauth`

- Issuer `<origin>/oauth`: `/oauth/authorize`, `/oauth/token`, `/oauth/register`, `/oauth/revoke`, metadata at `/.well-known/oauth-authorization-server/oauth`, protected-resource metadata at `/.well-known/oauth-protected-resource/mcp`. (`/register` stays the dashboard signup route.)
- `platform/mcp_oauth.py` implements the SDK provider over new owner-scoped tables (migration `020_mcp_oauth.sql`, schema inventory, erasure):
  - `mcp_oauth_clients` — dynamically registered clients. Open DCR while remote MCP is enabled (Claude/ChatGPT connectors need it), with a strict per-IP limit, a global cap on clients without a grant, 24-hour pruning of such clients, and an admin runtime kill switch in `/admin` (`app_settings`). Redirect URIs must be exact public `https://` URIs or loopback `http://127.0.0.1`, `http://[::1]` or `http://localhost` (any port); fragments, userinfo and private, link-local or other non-public IP literals are rejected. Confidential clients' secrets are never stored: they are an HMAC of the client id under a master-key-derived subkey.
  - `mcp_oauth_requests` — pending authorization requests (hashed id, 10 minutes) between `/oauth/authorize` and consent.
  - `mcp_oauth_grants` — one row per user and client: approved scopes, created and last-used times (`last_used_at` written at most every 300 s, like sessions).
  - `mcp_oauth_codes` — hashed, single-use, 5-minute codes bound to grant, client, redirect URI, PKCE S256 challenge, resource and scopes.
  - `mcp_oauth_tokens` — hashed opaque access tokens (1 hour) and rotating refresh tokens (30 days). Reusing a rotated refresh token revokes the grant.
- Tokens are bound to the resource `<origin>/mcp` (`validate_token_resource=True`); every use re-checks the grant, `active=1` and `approval_status='approved'`.
- Login and consent reuse dashboard sessions: signed-out users go through the normal login (password or Google) and return to `/oauth/consent`. Consent is a CSRF and origin-checked `POST`; it shows the client's self-declared name as unverified, the redirect host and the requested capabilities as separate checkboxes. Granting `write` or `run` requires recent authentication (`RECENT_AUTH`, 15 minutes). The consent page allows `form-action 'self' <validated redirect origin>` and every `/oauth/*` response uses `Referrer-Policy: no-referrer`.
- **Account → Connected apps** lists grants with scopes and last use, with a revoke button. Password change or reset, admin disabling and erasure delete grants and tokens in the same transaction as sessions.
- The worker prunes unused clients, expired requests, codes and tokens.

### 3. Scopes are capability tiers, enforced on the server

| Scope | Grants | Consent default |
| --- | --- | --- |
| `read` | the six read tools; SQLite opened with `readonly=True` | required |
| `write` | `set_decision`, `save_note`, `record_application`, `update_application` | unchecked |
| `run` | `start_run` (AI spend within budgets) | unchecked |

`tools/list` only returns tools the token's scopes allow and `tools.call()` re-checks the scope, so a read-only connection cannot reach a write path even if a client ignores the list.

### 4. Prompt-injection containment

1. **Least privilege per connection.** An assistant can be connected read-only; write and run are separate grants, each needing recent authentication, and revocable from Connected apps.
2. **Untrusted-content envelope.** In remote responses every posting-derived field (title, company, location, description, AI brief, summaries, evidence, reasons, triage reasons) sits under an `untrusted` object labelled with its source. These strings are normalised first: control, bidirectional-override and zero-width characters are removed and lengths are capped. Untrusted text never appears in server instructions, tool descriptions, annotations or error messages.
3. **Smaller surface by default.** Remote `get_position` omits the stored description unless `include_description=true`, and then caps it at 12,000 characters; list views return short summaries only.
4. **No exfiltration channel in the server.** No tool sends data anywhere (no email, Telegram, web fetch or webhook). Notes written through MCP never enter AI prompts, ranking or digests (existing invariant), so injected text cannot propagate into later evaluations.
5. **Bounded blast radius per grant.** At most 30 writes per 10 minutes and 120 per 24 hours (so a hijacked grant cannot churn past the 50-version note history), and at most one `start_run` per 10 minutes and 6 per 24 hours, on top of the active-run rule and run/monthly budgets. Hitting a limit returns a fixed tool error and feeds `security_abuse_spike` telemetry. No bulk or delete tools.
6. **Reversible and auditable.** Decisions can be changed back, note `replace` keeps versions, and every remote write records a content-free `mcp_oauth_grant_events` row (grant, tool, target ids, outcome, time) shown under Connected apps.
7. **Logs** record only a client hash, tool name and outcome — never arguments, content or tokens.

### 5. Rate limiting for multi-user hosting

Authenticated `/mcp` calls are limited per grant and user, not per IP, because hosted connectors share outbound IPs across users. `/oauth/register`, `/oauth/token` and unauthenticated `/mcp` requests keep strict per-IP limits.

### 6. Delivery

1. Authorization server: tables, provider, `/oauth` routes, consent, Connected apps, admin registration switch, revocation hooks, erasure and pruning (no `/mcp` yet).
2. Remote `/mcp`: scope enforcement, untrusted envelope and normalisation, per-grant limits, grant events, docs.

## Alternatives considered

- **Human confirmation through MCP elicitation.** In `mcp==2.3.0` elicitation needs stateful SSE sessions (`json_response=True` disables server-to-client requests), which conflicts with stateless multi-user serving. Revisit when stateless multi-round-trip input is broadly supported by clients.
- **Personal access tokens only.** Simpler, but Claude and ChatGPT connectors require OAuth. Could be added later for CLI use on the same grant/token tables.
- **Delegating to Google or another IdP.** Accounts can be password-only, and consent and revocation must stay in Job Radar anyway.
- **Separate MCP container.** Better isolation from `web` memory, but it needs proxy and release-script changes and still shares login sessions for consent. Stateless JSON mode keeps the in-`web` overhead small.
- **Client ID Metadata Documents.** Preferred by newer MCP clients, but the server SDK does not implement it yet and it requires outbound fetches; adopt when available.

## Consequences

- Hosted users can connect Claude, ChatGPT, Claude Code or Codex with one URL and a browser consent, choosing read, write and run separately.
- Remote access adds security-sensitive tables and routes that stay inside the auth-and-security invariants (hashed tokens, revocation with sessions, erasure, sanitised logs).
- The untrusted envelope changes the remote response shape relative to stdio; stdio can adopt it later for consistency.
