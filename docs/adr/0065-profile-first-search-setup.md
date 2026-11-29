# 0065: Profile-first search setup

The generation readiness link and initial-plan presentation are extended by [0071: Automatic search setup checklist](0071-automatic-search-setup-checklist.md).

Status: Accepted

Date: 2026-11-16

## Context

Profile-based generation already creates validated role queries, but Search setup exposed the complete manual query editor, presets and API syntax alongside it. Saved searches and pending/generated drafts were hard to distinguish. Users should be able to configure collection without knowing the source API.

## Decision

Lead with **Current search**, described from live owner settings independently of submitted editor drafts. Show role names and effective collection filters, actual shared work destinations and language policy, with extra roles and paused entries in disclosures. Label legacy default engineering collection honestly rather than presenting the manual editor's fallback backend preset as the active plan. A fully paused plan stays paused; evaluation of existing positions remains available.

Make **Generate/Regenerate from profile → Preview → Use this search** the main flow. Retain the short key/budget/privacy disclosure and existing explicit paid action, worker progress/cancellation, safe sample counts and errors. Example positions are expandable. Applying still uses the existing validated, owner-bound, profile/plan-checked action and replacement confirmation; generation never changes the active search. Once current queries equal a generated plan, show the active summary instead of duplicating the full preview. If the profile subsequently changes, retain that truthful active state and suggest regeneration without changing anything.

Put manual query forms, built-in/private presets, query syntax, generated requests/JSON and editing a generated draft inside **Advanced**. Collapse it on ordinary visits. Open it for manual previews, validation errors and manual/preset mutations, preserving raw invalid drafts and existing revision checks. An explicit bounded `advanced=1` local destination retains that workflow through navigation; it grants no access or work permissions.

Refresh the generated-preview and generated-API regions separately. Never replace the Advanced manual editor while polling; existing dirty-form guards continue protecting unsaved input. Retain native forms, keyboard controls, no-JavaScript generation refresh, copy controls and readable phone/200% layouts.

## Consequences

The common path uses a profile and a preview, while manual control remains available. A preview cannot masquerade as the saved plan, and editing a profile does not silently replace active queries. Presentation-only properties distinguish actual plan equality from freshness without changing the existing Apply contract. No migration, provider/model/prompt/cache change, automatic source call, paid retry, pipeline run or notification is introduced.

Supersedes the always-visible editor and old action wording in [0054](0054-profile-based-search-suggestions.md). Existing generation, source validation, budget, ownership, preset and history contracts in 0042/0043/0054/0055/0058/0061 remain unchanged.
