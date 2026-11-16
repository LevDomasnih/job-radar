# Clear criterion cards verification

Date: 2026-11-16

Scope: [0063](../docs/0063-clear-criterion-cards-and-switches.md): top-right enable switch, clear name/type/purpose hierarchy and one state control per existing criterion.

## Checks

- Existing private-criteria and simple-destination suites passed (14 tests), confirming owner/default/private boundaries and compatibility with Location fit. After the editor state marker and safe-preview regressions were added, the private-criteria suite passed (nine tests).
- Added meaningful server checks for preserving live switch state across older open editor forms, disabled missing defaults, other owners and frozen queued settings, with no usage. Edited built-ins use their actual custom text; bounded previews and full editor content remain HTML escaped.
- Final browser flows cover WebKit at 375px, Chromium at 1440px and Chromium at 375px without JavaScript, including 200% text. Space/Enter toggle the native switch and persist state. Custom labels can be created/renamed, full rules edited and type-specific fields remain usable. Switch targets remain at least 48px high, status tags and duplicate editor checkboxes are absent, no horizontal overflow occurs and screenshots were visually inspected.
- Isolated real Compose HTTP smoke passed: accessible checked switches and purpose previews, native off toggle, explicit rule editing preserving the current off state and persisted readback, with no synthetic-account run/spending. The subsequent Save rules wording is covered by the final browser flow; underlying container behavior is unchanged.
- `git diff --check` passed. Required PR CI supplies full offline tests, package build and production/development Compose validation before merge.

## Focused self-review

Reviewed the full diff and directly affected native POST/validation/error routes, criterion ownership/default handling, live enabled-state merge, shared styles/touch/focus/high-contrast treatment and template helper/escaping. Stored names, IDs, kinds, instructions, weights, ranking rules, paid keys and snapshots are unchanged by rendering. The new editor marker deliberately preserves the live current flag rather than reapplying a hidden stale value; legacy forms retain their contract. Preview text is presentation only; known summaries require exact ID/kind/instructions, while custom content uses escaped bounded text and retains the full editor.

No new API, script dependency, browser storage, provider call, migration, pipeline or notification is introduced. Native forms and existing unsaved-navigation behavior remain in place. Review/testing is focused rather than an independent/full codebase audit. Production/local before-and-after digests and exact-image/HTTPS/readiness checks are performed as deployment verification after merge.
