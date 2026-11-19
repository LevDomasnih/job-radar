# 0077: Reusable guide and Overview configuration checklist

- Status: Accepted
- Date: 2026-11-18
- Extends [0071](0071-automatic-search-setup-checklist.md) and [0074](0074-focused-search-setup-subpages.md).

Guide address, menu icon and card layout superseded by [0079](0079-how-it-works-address-and-single-column.md).

Execution-mode readiness now requires an explicit manual-only or automatic choice under [0083](0083-explicit-execution-choice-and-setup-ready-start.md).

Overview checklist columns and the Pipeline & budget status are superseded by [0085](0085-overview-pipeline-readiness.md).

## Context

The one-time setup form did not explain vacancy collection versus evaluation and had no permanent navigation entry. Overview flagged an unchosen search, while the generic profile reminder did not show the actual missing inputs or other configuration.

## Decision

Use `/setup` for an authenticated, reusable **How it works** guide. Place its own menu link between Notes and Settings, with a distinct information icon. Use a numbered responsive card grid, an ochre collection-versus-evaluation summary and a peach paid-work notice. Explain profile and destinations, collection preferences and explicit search activation, evaluation criteria and ranking, AI keys and spending, pipeline execution and optional notifications, and manual application tracking. Link to each configuration destination and to Overview. Retain the bounded owner/CSRF-protected historical setup POST for existing clients; current editing lives in the section forms.

Default password and Google sign-in to Overview, preserving explicitly requested valid local destinations. The private first-admin join still opens the guide. Incomplete run admission returns to Overview's actionable checklist. The guide never saves settings, marks setup complete, starts work or makes provider requests.

Replace Overview's choose-search notice and the global generic profile reminder with one read-only, linked configuration checklist. Reuse the search-generation checklist's native disabled checkboxes and links. Group profile/search, filtering/ranking, connections/budget and pipeline execution. Keep missing items visible and collapse ready settings in a native disclosure so ordinary Overview content remains easy to reach. Derive readiness from owner settings, actual CV/target-role readiness, profile admission state, explicit search initialization, current credential presence and revision-bound failure status, and available per-run/monthly allowance including held reservations. No provider checks run on GET.

Valid saved defaults count as configured. Optional profile additions, compensation, product preferences and filtering notes need no invented acknowledgement. A chosen but deliberately paused search stays configured. Rules-only evaluation without AI briefs needs no key or AI allowance. Manual execution is valid; automatic schedules remain opt-in. Disabled notifications stay optional; enabled email requires a verified address, and enabled Telegram delivery/commands require their token and destination/controller. Runtime worker/mail outages and administrator schedule holds remain visible in their existing operational surfaces rather than becoming permanent configuration tasks. Saved credentials do not claim provider verification or available credit.

Use the existing ochre notice token for the Overview warning, peach for incomplete rows and sage for ready states. Hide the entire warning when all configuration rows are ready; the guide remains available. Keep neutral controls, native links, enhanced navigation, owner/session/CSRF guards, mobile menu and enlarged-text reflow. No migrations, stored completion flags, browser persistence, semantic-key changes, automatic activation or paid actions are introduced.

## Consequences

New owners can follow concrete missing inputs from their default home screen. Returning owners can revisit the process explanation and adjust defaults without being forced through the old setup form. Existing search-generation readiness and server/worker admission remain authoritative and independent of presentation.
