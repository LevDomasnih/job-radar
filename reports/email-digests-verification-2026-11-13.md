# Email digest verification — 2026-11-13

Scope: independently selected email/Telegram channels, owner-scoped mail delivery, formatted email and live delivery history. Synthetic accounts, temporary databases, mock Telegram/OpenRouter transports and fake SMTP acceptance only. No real email, Telegram messages, paid AI or live collection were used for validation.

## Verified behavior

- All four channel combinations, shared filters, field validation, verified-address enforcement, CSRF/origin protection and section isolation. Forged recipient/user IDs cannot redirect notifications. Older Telegram submissions preserve email preferences. Bot linking preserves automatic-delivery opt-in; private command replies remain explicit and independent.
- Durable selection and run completion commit together. A second connection cannot see an uncommitted email; an injected intent failure rolls it back while retaining evaluations and a safe run error. Migration 022 preserves old table contents, raw settings, credentials and master key, introduces no email intent and defaults the new channel off. Database integrity/foreign keys remain valid.
- Email and Telegram deduplicate independently. Queued/uncertain email reserves matching job versions. Accepted email records material versions, preserving newer deduplication after an older explicit retry. Retry keeps the immutable original payload and creates no paid work/new job run. Quiet bot replies respect the separate email preference.
- SMTP failures, bounded backoff, restart recovery, checkpoint failure after provider acceptance, corrupted payloads, stale recipient, lost verification and disabled users. Ambiguous sends remain uncertain until acknowledged. Opt-out/admin disabling cancels queued mail. Daily digest allowance defers work without blocking account mail. The existing mail-cycle integration consumes an email intent without creating work.
- Multipart rendering preserves full summaries, escapes HTML/model/source text, rejects unsafe links and uses protected run/assessment destinations. Stable Message-ID, no bearer URLs, remote assets, external fonts or tracking. Provider errors remain fixed codes; SMTP credentials/raw replies are never rendered.

## Browser and operational checks

Chromium at 375/1440px covers channel combinations, saved preferences, 100%/200% text, cached run completion and live Queued → Accepted state updates. It also renders the synthetic email at both sizes without page-width overflow and with no network requests. The existing dashboard/Telegram settings workflow passes. Screenshots under `/tmp/job-radar-email-browser/` were inspected; the final phone email preview was checked again after removing repeated work-mode text.

Focused offline coverage includes the new delivery lifecycle plus existing Telegram, SMTP/TLS, bot, migration, application-state and settings tests. Required PR CI provides the complete offline suite, package build and Compose validation. Successful checks for unchanged inputs are reused; no real mail delivery or inbox placement is claimed. The [committed HTML preview](../tests/fixtures/email-digest-preview.html) is illustrative, not an email-client receipt.

The isolated branch stack uses `.env.example` on loopback with account bootstrap disabled. Production/local upgrades use private database/key backups and raw before/after application-history, credential and configuration fingerprints. Email remains disabled for all preexisting accounts until they explicitly opt in. No environment or dependency changes are required.
