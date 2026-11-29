# 0025: Persistent sessions and deliberate account setup

- Status: Accepted; invite-only admission and password-only confirmation superseded by [0027](0027-google-sign-in-and-account-approval.md).
- Date: 2026-11-12
- Extends [0005](0005-account-owned-evaluation-and-secrets.md) and [0008](0008-reviewed-public-deployment.md).

## Context

The user wants long-lasting sign-in with safe credentials and account access. Fixed seven-day sessions and a second login after invitation acceptance added friction. Production had no accounts; development identities and tokens must not become production defaults.

## Decision

Offer an explicit trusted-device choice at login and invitation acceptance: 30-day inactivity and 90-day absolute limits. Shared devices use browser-session cookies, 12-hour inactivity and one-day absolute limits. Store logical devices separately from hashed bearer tokens. Renew activity on ordinary authenticated requests, excluding static assets and automatic progress refresh. Rotate after one day with a 60-second previous-token grace interval. Previous tokens cannot rotate or overwrite the new cookie. Serialize renewal with revocation; deleting a device invalidates its entire token family. Password changes, CLI resets and disabling accounts revoke affected sessions. Preserve existing session deadlines.

Require authentication within 15 minutes or rate-limited password confirmation for credential changes/checks, Telegram linking/destination/command-access changes, spending-limit increases, session revocation and administrator access/shared-identity changes. Ordinary browsing, statuses, notes, queue settings, reductions and evaluations stay usable without another login.

Invitation acceptance signs in directly to first-run profile setup. New invited users confirm their own background; existing accounts/settings remain intact. Before any users exist, an operator can issue a hashed one-time 24-hour administrator setup invitation, written to a new mode-0600 file without printing its bearer URL. Acceptance rechecks the empty database transactionally. Production users choose their own passwords and supply tokens separately.

Restrict database/WAL/SHM files to 0600 and new database directories to 0700. Preserve the persistent key and private backups. Public HTTPS, Secure/HttpOnly/SameSite cookies, CSRF and owner scoping remain required.

## Consequences

Trusted-device users can remain signed in for months, with occasional confirmation for sensitive changes. Renewal/revocation need concurrency tests. Host and DB+key backup access remain trusted; encryption is at rest. Development identities, credentials and history are not copied into production automatically.
