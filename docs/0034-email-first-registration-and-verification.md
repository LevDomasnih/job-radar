# 0034: Email-first registration and verification

Status: Accepted

Date: 2026-11-13

Supersedes: the registration/ownership-proof portions of [0028](0028-open-signup-and-approval-email.md).

## Context

Public password signup previously accepted an unverified email and a password together. Administrator approval did not prove that the person choosing the password owned that mailbox. Verification must not validate an earlier claimant's credentials, activate access automatically or block delivery behind long AI runs. There are no ordinary users to migrate; preserve existing operator administrators and all historical data.

## Decision

Use email → verification link → password/confirmation → administrator approval. The initial request accepts no password. A read-only link GET cannot consume a proof; it places the bearer in a short-lived HttpOnly, Secure (HTTPS), SameSite-Lax, path-scoped cookie and redirects to a clean password form. Lax permits this top-level GET redirect from webmail; consuming the proof still requires origin and anonymous CSRF checks. A CSRF-protected POST hashes the chosen password, rechecks the proof under a write transaction and atomically records ownership. It removes preclaimed passwords/Google identities/sessions and invalidates all other proofs. It creates no session and leaves access inactive.

Proofs use 256 random bits, hash-only lookup and a 24-hour single-use lifetime. A purpose/account/message-bound encrypted delivery payload uses the existing persistent master key and is erased after accepted, terminal or uncertain sending. Startup must not replace a missing key if pending encrypted proofs exist. No tokens appear in application logs, rendered forms or referrers. Message links use the configured deployment origin.

Requests have uniform responses, IP/global throttling, a 60-second resend cooldown and at most five messages per address per rolling day. Suppress duplicates while a queued/in-flight message exists. Earlier unused proofs remain valid until expiry/completion so public resends cannot invalidate a legitimate link. Ambiguous sending is never automatically replayed; an explicit fresh bounded request can issue another proof.

Google skips email/password setup only with authoritative ownership proof: Gmail or a verified hosted-domain identity. Other new Google claims enter email/password verification without binding Google; authenticated explicit linking remains available later. Administrator approval remains mandatory for either method, and both approval and re-enabling require ownership proof plus a usable sign-in method. Administration separates unfinished verification from ready-to-review accounts; rejection invalidates proofs. Reopening an unverified rejected signup cannot activate it.

One mail thread inside the existing exclusive worker owns a separate SQLite connection/Vault and delivers both message types independently of AI processing. Preserve TLS, bounded retries and uncertain-send handling. Join it before releasing the worker lock. A stopped sender causes the worker loop to fail for supervised restart instead of silently leaving mail unattended. Use existing SMTP configuration without new environment fields or paid AI calls.

Migration 020 adds only the proof/outbox table and indexes. It does not verify historical emails, mutate credentials, grant access or send bulk messages. The existing operator administrators retain access; no ordinary-user grace policy is introduced.

## Consequences

Email signup needs working outgoing SMTP and an accessible mailbox. Users verify once; persistent-session limits remain unchanged. Mail-provider acceptance cannot guarantee inbox arrival. Expired/failed links can be replaced within limits, and admins can observe delivery status without seeing proof tokens. The added table retains delivery history while bearer payloads are short-lived. Private first-administrator bootstrap remains an operator-only exception.
