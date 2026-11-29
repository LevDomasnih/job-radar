# 0026: Direct everyday actions and guided connections

Global export placement superseded by [0078](0078-settings-exports-without-top-bar.md).

- Status: Accepted
- Date: 2026-11-12
- Extends [0009](0009-monochrome-console-interface.md), [0014](0014-private-telegram-commands.md) and [0023](0023-application-statuses.md).
- Uses the account protections in [0025](0025-persistent-sessions-and-account-setup.md).

## Context

The [UI/UX review](../../reports/ui-ux-security-review-2026-11-12.md) found buried job actions, lost navigation context, long mixed settings forms, misleading connection badges and extra run navigation. The user requested implementing the improvements while retaining the monochrome console style and processing guarantees.

## Decision

Put status actions on cards and near the vacancy title. Status-only writes preserve notes, labels and overrides, make no external request, and offer undo with an expected-state guard against later edits. Remember inbox context per account and validate local login/POST return destinations. Collapse metrics, provide a visible mobile menu, increase supporting text size and keep advanced company/criterion controls expandable. Generate optional criterion IDs and keep weights in Preferences. Human-readable assessment history retains its original JSON endpoint; label the existing full-pool export Export workspace.

Split Connections into credentials, AI/spending, queue and Telegram sections. Save sections independently, preserve safe validation drafts and guard unsaved forms; never repopulate passwords/tokens. Saved credentials remain unverified until an explicit bounded metadata check. OpenRouter checks call only `/api/v1/key`; Telegram checks use `getMe`. Checks make no AI generation or message send and never echo upstream bodies or credentials.

Telegram private linking uses a hashed one-use ten-minute nonce in a `/start` deep link, bound to the active account and currently saved bot token. Accept only fresh genuine private messages and reject controller collisions. Commit binding, cursor and confirmation reply intent atomically. Preserve negative group destinations when relinking a private controller. Linking enables private commands/digests without requiring users to find numeric IDs; advanced manual IDs remain supported. Preserve one listener per bot and existing webhooks.

Open new or existing active runs directly. Refresh live regions while preserving scroll/expanded evidence; pause while hidden or editing, resume on return and back off on network failures. Use mobile run cards and desktop tables. Incomplete new profiles cannot start web/bot runs. Keep budgets, cancellation, uncertain-delivery acknowledgements and paid-request retry rules.

## Consequences

Common actions take fewer steps and connection state is clearer. Metadata checks establish key acceptance, not available credit, model access or future delivery. Telegram linking needs replay, expiry, ownership, collision and rollback coverage. Public and development databases remain independent. UI changes never implicitly launch paid processing or send messages.
