# Interface copy verification — 2026-11-13

Scope: workspace, onboarding, authentication status, company forms, connection settings, runs, account and administration. The review removes decoration and repeated instructions while retaining meaningful status, source context, errors and consequential action guidance.

## Changes

- Removed route-like page captions, footer slogans, repeated subtitles/privacy branding, noninteractive onboarding integration cards and obvious per-form instructions.
- Shortened salary, ranking, evidence, queue, provider-sharing and company-note guidance. Credential fields now distinguish API key from bot token. The Product interests field retains its accessible name without repeating the section title visibly.
- Moved session-duration policy into an Account disclosure. Existing advanced job-age and Telegram destination disclosures retain their detailed behavior. Shared password-confirmation forms keep the field/action without repeating the policy paragraph for every form.
- Kept unverified-posting attribution, source passages, confidence uncertainty, write-only credentials, budget reservations, password sign-out consequences, administrator scope, actual errors and recovery actions. Destructive confirmation prompts and duplicate-delivery/email consent are unchanged.

## Verification

An offline synthetic-account check compared the previous release with the changed interface. All form/control contracts retained their names, actions, values, validation constraints, CSRF fields, confirmation attributes and consent controls; cosmetic classes, placeholders and accessible-label text were excluded from that structural comparison. Eighteen workspace/error routes passed at 375/1440px and 100%/200% root text: 72 layouts, no document-width overflow, 16px control text and 48px minimum control height at default size. Session policy remained accessible through its disclosure. Screenshots of the phone preferences and desktop connections were inspected. A final eight-layout check covered the two label refinements.

Illustrative main-region word counts with the same synthetic data:

| Screen | Before | After |
| --- | ---: | ---: |
| Preferences | 189 | 79 |
| Connections | 137 | 65 |
| Profile setup | 134 | 60 |

These counts include form labels/data and are an observation, not a text-length rule. The goal is clarity rather than removal of necessary information. Synthetic captures/results are under `/tmp/job-radar-concise-copy/` and `/tmp/job-radar-concise-copy-delta/`.

Focused dashboard, company-note, ranking and everyday-workflow checks passed: 85 tests. Six existing browser cases passed for dashboard edits, settings errors, private company/ranking surfaces, signup, email verification, approval and mocked Google identity; the dashboard and mobile OAuth cases were rerun after the final label/status-copy changes. No new mirror tests were added for wording. Required PR CI supplies the full offline suite, packaging and Compose validation.

The branch Docker stack uses `.env.example`, loopback-only access and no managed-account bootstrap. Production/local upgrades use the reviewed main-release workflow, private backups and raw before/after account/history/credential fingerprints. No schema, settings, secrets, processing behavior, live provider calls, real email or Telegram messages are introduced by the cleanup.
