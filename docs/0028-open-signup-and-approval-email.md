# 0028: Open signup with approval email

Status: Accepted; registration ownership proof superseded by [0034](0034-email-first-registration-and-verification.md). Supersedes invitation admission in [0027](0027-google-sign-in-and-account-approval.md).

Date: 2026-11-12

## Context

Invitation links made it harder to discover and join Job Radar. Users supply their own AI and optional Telegram credentials, while administrators still need to control account activation and shared collection resources. New users should know when they can sign in without repeatedly checking the site.

## Decision

- Anyone may register with a password or optional Google sign-in. Every normal new account is pending and inactive until an administrator approves it. Signup responses remain generic for duplicate emails. No development credentials or shared AI keys are supplied.
- Remove ordinary invitation creation, revocation and admission, including implicit Google-email activation and the legacy account toggle. Keep existing invitation rows as inert history. The operator-only first-administrator setup link remains single-use and requires explicit bearer proof, including for Google; a pending registration cannot block it.
- Administration lists pending, active and disabled accounts. Approve/reject/enable/disable use role checks, CSRF, recent authentication, expected-state checks and transactional session revocation. Administrators see admission metadata, never private workspaces or keys.
- Approving or first enabling an account inserts one unique approval-email intent in the same SQLite transaction. Repeated activation does not create another notice. Disabling cancels queued notices; already sending mail may still arrive. Re-enabling a cancelled notice requires an explicit email retry.
- The existing single worker processes at most one due email per loop, before another job run. Mail can wait behind an active run. SMTP has verified TLS: implicit TLS on 465, required STARTTLS otherwise, with ten-second socket-operation timeouts. Only the worker receives operator SMTP credentials.
- Temporary SMTP rejections and connection failures before DATA retry up to three times with one/two-minute backoff. Permanent rejections require operator correction and explicit retry. Lost DATA acknowledgement or worker interruption marks delivery uncertain; never automatically resend it. Retrying uncertain delivery requires administrator acknowledgement of possible duplication. Provider acceptance does not guarantee inbox placement.
- Plain-text and HTML emails link to normal sign-in and describe personal OpenRouter/optional Telegram setup. They contain no password, session, activation bearer or provider key. Email delivery does not verify mailbox ownership or bypass login.
- Missing or invalid SMTP configuration keeps notices queued and is visible in Administration. Configuration is read on worker startup. SMTP provider account, verified sender and DNS delivery configuration are operator responsibilities; there is no mailbox API, web scraping or AI in this process.

## Consequences

Signup becomes a short public flow with one administrator decision. Admission is independent of mail availability and provider failures cannot lose approval intent. Operators need one SMTP configuration for service mail; users continue to own their AI and Telegram connections. Password email claims remain unverified until separately established: admins must confirm the person before approving. Google identity linking, trusted sessions, account isolation and persistent data remain unchanged. Existing API credentials, histories and bootstrap files survive migration 018.

See [signup and email operations](signup-and-email.md). Tests use offline SMTP/Google transports and synthetic browser users; they send no live mail or Telegram messages and make no paid AI requests.

Email-first registration and proof-required approval are defined in [0034](0034-email-first-registration-and-verification.md); retain this record as admission/email history.
