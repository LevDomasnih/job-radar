# 0047: Private defaults and custom evaluation criteria

Status: Accepted. Extends [0005](0005-account-owned-evaluation-and-secrets.md), [0035](0035-posting-fit-without-company-or-growth-scores.md) and [0037](0037-concise-task-focused-interface-copy.md).

Date: 2026-11-15

## Context

Criteria already live in each account's settings, but the page mixed default and custom entries, explained types only in a short slogan, and exposed an optional internal identifier. Removing a default also made it unavailable through the page. The interface did not clearly connect criteria to AI evaluation, matching and notification qualification.

## Decision

- Keep the existing owner-scoped settings model. The site provides default templates; each account independently stores enabled state, instructions, weights and custom entries. Show separate Default criteria and Your custom criteria sections. Editing a default changes only the current account's copy. Do not synchronize or replace existing customizations when templates evolve.
- Offer direct Enable/Disable actions for both groups. Preserve each criterion's instructions, options and weight when toggled. Default identities remain available as disabled choices if absent from saved settings; a GET never restores/enables them. Explicit enable copies the current profile-appropriate template for that owner. Disable defaults rather than deleting their catalog entries. Custom entries may be removed.
- Keep stored criterion IDs unchanged for assessments, feedback and history. Generate new custom IDs on the server (`custom_` plus random hexadecimal data); never ask the user to choose one or accept a supplied ID for creation. Preserve identity on rename, and give a removed/recreated criterion a fresh identity so old vacancy corrections do not attach by name. Editing/toggling an unknown private ID returns 404 rather than creating it in another account.
- Explain the selected type beside Type: requirements return met/unmet/unknown and gate review/optional exclusion; ratings produce 0–10 values combined by personal weights, with unsupported values unknown; labels choose a listed category without contributing to Match. Keep the options and low/middle/high rubric fields conditional with JavaScript, while native forms remain usable without it.
- Use three brief sentences to explain enabled criteria's role in AI screening, Match and notifications, account privacy, collection through Searches, and new-run/history behavior. Existing queued/running settings snapshots and past assessments remain unchanged. Saving/toggling starts no pipeline, provider call or notification.
- Serialize each criterion mutation's settings read/write under a short SQLite write transaction. Retain authentication, CSRF/origin checks, validation and the 30-entry settings limit. No schema, provider semantic version, dependency or credential changes.

## Consequences

The page exposes account preferences rather than internal record management. Defaults can be recovered without silently enabling them, custom data stays private, and labels remain descriptive. Meaning/enabled-state changes invalidate affected personal assessment identities through existing semantic keys; weights still recalculate locally. The page makes no guarantee that source claims are verified facts. Existing custom IDs and edited default meanings remain intact; creation's former optional-ID field is intentionally removed.

[Verification](../../reports/private-criteria-verification-2026-11-15.md).
