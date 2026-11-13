# 0005: Account-owned evaluations and encrypted credentials

The personal salary target is superseded by [0032](0032-single-salary-target-and-benefit-flags.md); account ownership and encrypted credential decisions remain in force.

- Status: Accepted
- Recorded: 2026-11-08
- Extends: [0002](0002-vacancy-identity-and-ingestion-history.md), [0003](0003-evidence-based-classification.md)

Company/product library sharing is extended by [0017](0017-company-product-evidence-library.md): accepted official-site public research may be shared; all manual evidence and personal assessments remain account-owned.

## Context

The user requested implementing the evaluation/inbox plan with dashboard-editable preferences and credentials, designed for multiple users. Private profile data must not be mixed with the shared vacancy corpus.

## Decision

Share normalized vacancies and source collection history. Scope profiles, criteria, company evidence, evaluation versions, feedback, application runs, spending and Telegram delivery records by authenticated `user_id`. Every web read/mutation of private records applies the owner predicate; administrator access manages account availability and invitations, not other workspaces.

Use invite-only accounts, Argon2 password hashing, opaque random session cookies whose digests are stored in SQLite, CSRF tokens and origin checks on mutations. Sessions expire after seven days; password changes or access revocation invalidate them. Do not log request bodies or access URLs containing invitation codes.

Encrypt saved credentials with Fernet. Include owner and purpose inside the authenticated encrypted payload to reject ciphertext moved across accounts. Keep one persistent 0600 master key outside Git and the image. Credential forms only replace/remove; subsequent reads return connection status and update time, never secret values. Server requests use fixed provider origins. Account isolation does not protect secrets from the host administrator who controls both storage and the key.

## Consequences

Several invited users can independently configure rankings and provider accounts while reusing source data. The database and master key must be backed up together and restored with correct ownership. Losing the key prevents credential recovery. This initial deployment has individual accounts, not shared organizations or collaborative workspaces; SQLite ownership predicates are enforced by application code and tested for cross-account access.
