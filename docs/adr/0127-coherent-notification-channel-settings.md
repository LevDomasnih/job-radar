# 0127: Coherent notification channel settings

- Status: Accepted
- Date: 2026-12-01
- Refines the notification layout and website-only behavior in [0125](0125-unified-notifications-setup-and-mobile-bar-stability.md).

## Context

Connecting Telegram inserted controls into Delivery channels while leaving connection management in a separate panel. Website-only mode unchecked delivery channels but left bot commands enabled and external setup controls visible. Digest filters did not clearly identify which channels they affected.

## Decision

- Keep Connectors' API keys and Notifications tabs. Notifications uses a single bounded column with a website-only choice, Telegram, Email when available, shared digest preferences, Advanced setup, and one notification save action.
- Checking **Keep website only** immediately hides all external channel options, including connection management and Advanced setup. Saving disables email, Telegram digests, and bot commands, preserves linked chat/controller IDs, credentials and digest preferences, and cancels pending Telegram linking requests so an old Start link cannot reactivate notifications. Existing queued-email cancellation and Telegram opt-in checks continue to apply.
- Keep draft choices intact when toggling website-only before saving. Commands-only accounts are not website-only. A pending Telegram linking request remains visible on return from Telegram.
- Put Telegram connection status, digest opt-in and bot commands in one section. Keep relinking/disconnection in **Manage connection** and personal bot credentials/manual destinations in **Advanced setup**. Pending linking and conflicts remain visible above management disclosures.
- Put **Send email digests** below Email's heading and account address. Retain verified-address and service availability notices.
- Label common filters **Shared digest preferences** with **Applies to email and Telegram digests.** Show them only when at least one digest channel is selected; they do not filter failure alerts. Saving without a digest channel preserves these inactive preferences.
- Associate preference inputs with one native form via `form` attributes, keeping connection/credential mutation forms separate and CSRF protected. Use native disclosures and CSS checkbox visibility for the no-JavaScript fallback; enhancement synchronizes visibility, hidden-field validation and the save label. Asset revisions continue to hash all JavaScript and CSS automatically.

## Consequences

Connection changes update one stable section instead of adding a second competing Telegram panel. Website-only has consistent visible and persisted behavior, and re-enabling notifications does not require reconnecting. No schema migration, new channel, background work or delivery replay is introduced.
