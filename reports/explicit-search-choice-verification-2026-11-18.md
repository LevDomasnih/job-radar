# Explicit search-choice verification

Date: 2026-11-18

Scope: changes from `8641d837267c7fecf85bc4eb4814907fbcb99467` on `codex/explicit-search-choice`. Focused subscription self-review, not an independent or full application audit.

## Behavior

- New settings and each account-creation path have no assigned queries. GET/profile completion never chooses a search. Current search says Not selected and offers presets, profile generation or manual Advanced editing.
- Ten unselected starter role groups compile only bounded title alternatives. Multiple groups can be previewed without an AI key or budget. Preview/edit make no work, source request, charge or settings write. Use saves the reviewed groups and initializes atomically for the authenticated owner.
- Use rechecks the active plan and the selected catalog definitions. Changed plans/definitions fail with a recoverable preview instruction; stale HTML cannot silently apply newly changed preset wording. Invalid/duplicate/oversized selections fail without activation. Native CSRF/origin checks remain.
- Manual enqueue, scheduler, Telegram and worker collection all enforce initialization. Runs & delivery disables only collection/pipeline controls and links the choice. Review/notification admission and intentionally paused plans retain their previous behavior.
- Migration 003 clears initialization for the exact historical automatically supplied stock query, including usage-based acceptance from migration 002. Stored settings, custom searches, profiles, workspace state and frozen run history remain. An explicit later confirmation survives reopening; this is a one-time request to choose again.
- Nonempty bounds remain for saved private presets, despite allowing an empty unchosen account. Existing vacancy keys and Sol generation are unchanged. The legacy CLI still uses its independent configured searches.

## Validation

- Focused search choice/setup, private plans, scheduling, Telegram, resilient discovery and workspace group: 110 passed before the final catalog-version/UI refinements.
- Final choice/setup/scheduling and Telegram guard group: 39 passed, including catalog-change rejection.
- Final choice, destination and queue group: 56 passed, including disabled collection controls and preserved evaluation access.
- Final migration/reconfirmation regression: 1 passed. These groups overlap and must not be added together.
- Initial full offline run: 986 passed, 12 failed, 93 skipped. Failures exposed old implicit-default/fixture-state assumptions; all twelve implicated cases passed in the updated focused groups. Established test fixtures now explicitly select their historical query, while unselected fixtures stay empty. Required PR CI validates the complete final tree.
- Affected browser suite: 8 passed, covering native 320px, enhanced WebKit 375px and Chromium 1440px, new preset selection/preview/edit/use and existing generation/checklist flows. Final preset flows reran after catalog-version and spacing refinements: 3 passed. Enlarged-text checks have no horizontal page overflow. A checkbox width conflict with general input styling was fixed and a test locator was scoped to the starter group.
- Reviewed screenshots: `/tmp/job-radar-explicit-search-browser/choices-{320,375,1440}.png` and corresponding preview captures. Forms retain native labels, focus, full-card touch targets, neutral selection and responsive wrapping.
- Schema inventory and whitespace checks passed. Changed documentation/report local links resolve. Full offline, packaging, Compose, browser and timing checks are required in PR CI before merge.

No live Freehire or paid model requests, Telegram/email messages, production data edits or deployment occurred during these local checks. Unrelated company-research artifacts were preserved. The exact final-head review and deployment result are recorded on the PR after verification.

## Review outcome

No unresolved blocking finding in the changed scope. Checked account creation, owner/CSRF/origin boundaries, stale-plan/catalog guards, explicit activation transactions, all collection entry points, zero-query settings, retained private-plan bounds, migration preservation, snapshot/paid-key separation, native/enhanced controls and the existing guarded release workflow. Presets are useful starting points, not a claim of complete title or market coverage.
