# How it works address and single-column guide

- Status: Accepted
- Date: 2026-11-18
- Supersedes the guide address, icon and grid layout in [0077](0077-reusable-guide-and-overview-configuration.md).

## Context

The reusable guide retained the old `/setup` address. Its information icon and two-column cards made the menu and reading order less clear to the owner.

## Decision

Use `/how-it-works` as the authenticated guide address and update workspace links, navigation admission and the private first-admin destination. Redirect authenticated GET requests at `/setup` to the guide; retain the historical CSRF-protected setup POST. Keep the menu entry between Notes and Settings, with its text and selected state but no icon. Stack all six numbered cards in a single broad column at every viewport size.

## Consequences

The address matches the page name, old links still work and the steps read in order. The guide remains read-only. Overview readiness, settings, queries, paid work, exports and account ownership are unchanged. Browser checks cover the six-card layout at phone and desktop widths, text enlargement, native/enhanced navigation and the legacy redirect.
