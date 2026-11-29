# 0027: Optional Google identity and administrator admission

- Status: Accepted; invitation admission superseded by [0028](0028-open-signup-and-approval-email.md)
- Date: 2026-11-12
- Extends [0005](0005-account-owned-evaluation-and-secrets.md) and [0025](0025-persistent-sessions-and-account-setup.md); supersedes their invite-only signup and password-only confirmation assumptions.

The explicit-link-only rule for verified password accounts is superseded by [0044](0044-google-sign-in-for-password-accounts.md). Other identity/admission rules have their later superseding records.

## Context

Users need ordinary password login, public registration awaiting approval, email-bound invitations and an optional Google sign-in button. Production and development must retain separate data and account-owned AI/Telegram keys. Public registration cannot let an attacker claim an invited email, replace an established identity or prevent initial administrator provisioning.

## Decision

Show password login first, Sign up underneath, and Google last only when both `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are configured. Use a fixed configured public origin; HTTPS requires Secure cookies, with HTTP permitted only on development loopback. Request only `openid email` through the authorization-code flow with S256 PKCE, state, nonce and a browser-bound ten-minute single-use transaction. Encrypt the PKCE verifier with the persistent master key; store only state/browser/nonce hashes. Validate RS256 signatures with bounded cached Google keys, issuer, audience, authorized party, nonce, issued/expiry times, verified email and stable subject. Use fixed endpoints, TLS verification, no redirects/retries, bounded strict JSON and a total network deadline. Never retain Google access/refresh/ID tokens or request offline access.

An uninvited signup creates a non-admin pending account without workspace access or a session. Administrator approval enables it; rejection/disable remains distinct, and future invitations cannot re-enable disabled accounts. Existing active/disabled accounts retain their previous status. Administrators can review email-verification metadata, approve/reject/disable/enable users, issue email invitations and revoke unused invitations. These controls reveal no other user's private workspace.

An unexpired email invitation automatically admits a matching authoritative Google identity (Gmail or Google Workspace), or any matching verified Google email accompanied by the invitation bearer link. Other Google third-party email accounts wait for approval unless they present that link. Password signup requires the invitation bearer link for immediate access; typing its email is insufficient. Invite possession or authoritative Google proof may reclaim a pending unverified email claim, replacing its password/identity bindings. Established accounts link Google explicitly from their authenticated Account page, after recent confirmation; never merge established accounts by email. Stable Google subject identifies returning users, even if provider email changes. The initial administrator invitation remains usable until an administrator exists, including when pending registrations already exist.

Reuse Job Radar device sessions and revocation. Google-only accounts confirm sensitive changes through a fresh, browser/session-bound Google round trip to the already linked subject. This confirms Google-account access and may reuse its existing Google session; it does not guarantee a new password/MFA challenge. Users resubmit the security change afterwards. Google-only users may add a local password after recent authentication; disconnecting Google requires a working password and signs out all devices. CLI recovery can enable a local password.

## Consequences

OAuth adds one JWT verification dependency and deployment-level client configuration, with no frontend SDK/CDN. Configured deployments allow only Google's account origin in CSP form-action for the authorization redirect; script, style and connection policy stays local. Google outages fail closed without stopping password login. Open registration is rate-limited before password hashing/provider calls. Server-side signup/approval/linking tests use signed synthetic tokens and mock transports; a real Google consent test requires the operator's client configuration. See [setup and operations](../installation.md).
