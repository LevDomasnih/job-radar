# 0048: Task-focused workspace navigation

Status: Daily destinations and Execution placement superseded by [0049](0049-separate-inbox-matches-and-tracking.md). Extends [0031](0031-progressive-workspace-navigation.md), [0033](0033-uniform-interface-controls.md) and [0037](0037-concise-task-focused-interface-copy.md).

Date: 2026-11-15

## Context

The flat Discovery workspace menu gave everyday vacancy work, initial configuration, company annotations and account administration equal prominence. On phones every destination required opening the same menu. Most activity after setup should stay within job search.

## Decision

- Keep Job search always visible: Overview, Inbox, Applications and Runs (progress, results and delivery history). Run progress/history belongs beside the daily work it describes. Preserve all existing URLs and page functionality.
- Put Preferences & weights, Evaluation criteria and Discovery searches under Search customization; Company notes under Metadata; Connections & budget, Account, optional Administration, account identity and Sign out under Settings. Budget, schedule and notification controls remain within their existing Connections & budget tabs.
- Use native details/summary for the three secondary groups. Collapse them on daily pages and open the destination's group on direct loads and enhanced navigation, including Back/Forward and job/company/run detail selection. Manual expansion is local to the current view; no new account preference or browser storage is needed.
- On phones show the four daily links in a two-column grid. More reveals only the secondary groups, closing after successful navigation. With JavaScript disabled, all group summaries remain accessible and native disclosures/links/forms still work. Preserve readable control sizes, focus, natural scrolling and enlarged-text reflow.
- Update selected links and group state within the persistent sidebar. Retain existing bounded intent prefetch, identity/UI revision validation, dirty-form protection and native authentication/logout. No new network requests, provider calls, schema changes or private-data caching.

## Consequences

Daily navigation is direct; infrequent setup and account work requires opening its group (and More on phones). The active group is discoverable when revisiting settings. Administration remains visible only to administrators and existing server authorization stays authoritative. Sign out remains reachable through Settings, including on phones, error pages and without JavaScript.

[Verification](../../reports/grouped-navigation-verification-2026-11-15.md).
