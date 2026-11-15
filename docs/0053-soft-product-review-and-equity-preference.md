# 0053: Soft product review and equity preference

Status: Accepted. Extends [0035](0035-posting-fit-without-company-or-growth-scores.md), [0052](0052-focused-preferences-and-education.md) and [0043](0043-reliable-discovery-and-private-presets.md).

Date: 2026-11-15

## Context

Product preferences only described positive interests. Users also need to recognize undesirable products without automatically excluding a position. The pipeline already extracts cited equity availability, but the compensation form could not express a preference for equity. The Discovery searches name also obscured the existing model: one active setup containing several collection queries, with private reusable presets.

## Decision

- Add bounded owner-private `product_anti_interests` text alongside positive interests. Supported overlap is a distinct `product_caution` yes/no/unknown observation with confidence, reason and source references. Require a real product passage; title/company metadata alone is insufficient. No web research or reputation inference. Missing/ambiguous product context stays unknown.
- Product anti-interests request human review rather than becoming a must-have requirement. A supported yes adds a ranking caution and routes the position to Needs human review, preserving its numeric Match. The flag alone cannot trigger exclusion or Jev's paid-brief skip. Positive product-interest scoring remains separate and dormant when no positive interests are supplied, including anti-interest-only profiles. Explicit unrelated requirements retain their normal behavior. Notification eligibility still follows the user's review/score settings.
- Both Jev and the text stage process product caution in the existing assessment request, without an extra HTTP call. Add the Jev questions/text schema field only when anti-interests are populated. The new context enters both independent semantic keys. Empty preferences preserve the original configuration/request shape and paid cache identity; historical assessments default to unknown rather than being rewritten.
- Show product cautions and cited passages in current position details, assessment history and run results, with a concise Inbox tag. Telegram/email include the review reason. Frozen run results retain their original caution and score; clearing preferences affects current processing, not history.
- Add **Equity expected** to Compensation. When selected, derive an independent **Equity availability** Match component from existing cited equity flags: yes = 10, explicit no = 0, unknown/uncited/zero-confidence = unknown. Unknown contributes missing coverage, never an invented zero or unmet requirement. Keep annual base salary, cash bonus and equity distinct; infer neither an equity value nor a total-compensation amount.
- Add owner-private `equity_weight` (0–100, default 1) to Ranking weights only while equity is expected. Its relative weight works like the other ratings; zero removes its contribution. Use an internal derived component identity that cannot collide with criterion IDs. Do not create a new AI criterion or mutate saved criteria. Checkbox/weight changes recalculate locally from stored equity evidence and do not invalidate paid AI caches, enqueue runs or send messages. Section saves preserve other settings, omitted old-client fields and unchecked form state on validation errors. Existing accounts default to equity preference off.
- Rename **Discovery searches** to **Search setup**, preserving `/searches`. Explain collection versus evaluation and the single active setup. Label its entries Query 1/2/etc., Save setup and Add query. Applying a preset replaces the active setup; saved presets remain private alternatives, not concurrent workspaces. Keep all existing queries/cursors, owner/revision guards, source parameter checks and the one-active-run-per-user guard. Do not narrow a user's existing collection plan silently.

## Consequences

Users can express concerns without losing potentially useful positions, and equity has a transparent, configurable scoring effect without additional generations. Review warnings remain based on unverified supplied claims. There is no migration, new provider, external service or credential. Deployment preserves existing settings, data, histories and keys. Enabling equity can change evidence coverage and notification qualification through normal local scoring; configuring anti-interests needs fresh assessment of the new preference.
