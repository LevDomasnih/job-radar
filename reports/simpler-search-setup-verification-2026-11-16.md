# Profile-first search setup verification

Date: 2026-11-16

Scope: current-plan descriptions, generated draft presentation, Advanced/manual/preset controls, live preview/API refresh and directly affected navigation/security interfaces. Base: `3f60a484fd519675e447b7ddc630e6a926a1bf63`. This is a focused implementation/self-review, not an independent/full application audit.

## Behavior and evidence

- Current search reads saved owner settings, never the manual draft or fallback preset. It distinguishes default engineering collection, active and fully paused plans, and describes effective languages, actual destinations and query filters. Extra roles are expandable; identical hybrid/office alternatives share a row only after comparing the actual arrangements. Submitted invalid/manual drafts cannot change this summary or stored settings.
- Explicit Generate/Regenerate → Preview → Use this search retains the existing owner key/budget, intent/admission/profile/plan guards, worker/source bounds and replacement confirmation. No GET, profile save or draft generation applies a plan. A currently used generated plan remains labelled active after profile edits, with regeneration guidance, without weakening the original stale-Apply contract.
- Manual queries, built-in/private presets, editing a generated draft and copyable API/JSON move under Advanced. Ordinary visits collapse it; manual previews/errors/actions reopen it and retain invalid input. The bounded local `advanced=1` destination does not permit external/duplicate/unknown values. Native forms and no-JavaScript paths remain usable.
- Current-view polling updates generated preview/API blocks and leaves the Advanced manual form intact. Existing dirty-form safeguards protect editing. Applied previews collapse into the saved summary; sample counts and unavailable/rejected-source warnings remain visible for unapplied drafts.

The 63 affected cases span `test_search_setup.py`, `test_search_suggestions.py`, `test_search_suggestions_browser.py`, `test_workspace_completion.py`, `test_reliable_discovery.py` and `test_workspace_completion_browser.py`. Focused runs passed after correcting a 200%-phone layout overflow and updating the native preset test to open Advanced. Reuse unchanged passing cases; the final summary/compact-location delta and WebKit Apply flow are rechecked separately. Browser coverage includes Chromium/WebKit, 320/375/1440px, native JavaScript-disabled forms, 200% text, live generation refresh, manual Apply/edit/save, copy controls and private preset actions. Updated desktop/phone captures were inspected.

The isolated Compose stack validates and becomes healthy. A synthetic account confirms saved-summary rendering, explicit generation availability, collapsed Advanced and invalid-draft preservation without runs, spending or provider/source calls. The final image and assets are checked before rollout. Production/pilot table/key digests are recorded before merge, with schema/FKs, accounts, settings, encrypted credentials/CVs, presets, histories and spending checked during rollout. Required PR CI runs the full offline suite, packaging and Compose validation.

No SQL migration, model/prompt/cache change, live provider/source request, real user credential/CV access, notification or persistent-data deletion is part of this change.
