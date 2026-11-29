# 0074: Focused search setup subpages

- Status: Accepted
- Date: 2026-11-18
- Supersedes the single-page presentation in [0065](0065-profile-first-search-setup.md); preserves its activation, snapshot and polling safeguards.

## Context

Search setup combined the current plan, ten starter choices, a sixteen-part checklist, generated previews, manual queries, a private library and API details. Adjacent actions also missed the scoped spacing rule. The user approved three creation subpages, generous spacing and meaningful use of the existing semantic palette.

## Decision

Keep one Search setup sidebar entry and `/searches` as the saved-plan landing page. An uninitialized owner sees an informational no-search notice and three separate method rows. A chosen plan shows its current summary, Edit search and Change search. Change search explicitly reveals the methods.

- `/searches/presets`: Starter presets with the neutral **Quick start** label. Ten native, unselected choices lead to a separate review response, then explicit Use this search or Adjust in Advanced. The catalog and review are never stacked together.
- `/searches/from-profile`: From your profile with the neutral **Tailored for you** label. Required automatic linked checkboxes remain visible; optional context and matching preferences are separate closed disclosures. Only required inputs gate generation. A generated draft leads with its review and actions; the checklist/regeneration controls collapse into a disclosure.
- `/searches/advanced`: Manual queries, the private search library and generated JSON/API details. Seniority, reusable-save controls and private presets use native disclosures. Manual queries lead through Review search, then Use this search or Adjust in Advanced. Review carries every query field and the original plan revision through native forms. Validation errors and draft-only actions retain the original revision rather than silently rebasing a stale draft. Existing private-preset Apply remains an explicit owner action.

Keep old `?advanced=1` and `?suggestion=<owner draft>` URLs usable. Old home-page anchors identify the corresponding method link. New subpages participate in authenticated workspace navigation and bounded login/POST destinations. GETs, previews, review and editing never persist a plan, initialize search or create paid/source work. Preserve authoritative CSRF/origin, owner, budget, admission, catalog and stale-generation checks. Saved settings, paid semantic keys, queued snapshots, history and the independent CLI are unchanged. No migration is needed.

Use the shared 48px controls with wrapping action gaps and stacked mobile actions. Keep meaningful metadata at least 14px and preserve 320px/200% reflow. Neutral method labels describe the approaches; sage marks required readiness, ochre marks changed sections and initial information, peach marks missing requirements and drafts awaiting review, and coral marks generation errors. Colors come only from the existing theme tokens and shared treatments.

## Consequences

The collection fetch limit also lives on Advanced with an independent save; see [0082](0082-simple-ai-spending-and-advanced-settings.md). Saving it does not save a query draft or initialize the search plan.

Each ordinary visit has one task. Every creation path requires an explicit final choice, and generated/preset searches stay editable in Advanced. Optional settings remain visible on demand without competing with required setup. Existing customizations, credentials and active work retain their behavior.
