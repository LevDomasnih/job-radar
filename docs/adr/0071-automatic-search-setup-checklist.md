# 0071: Automatic search setup checklist

Status: Accepted

Default-query presentation and presentation-only initialization superseded by [0073](0073-explicit-search-choice.md).

Date: 2026-11-18

## Context

Search setup previously offered only a profile-completion link when generation was unavailable. It did not distinguish required inputs from optional customization, explain which sections changed, or guide a new account from Overview to its first personal search.

## Decision

Place an automatic, read-only checklist in the profile-generation card. Required entries link to CV, target role, locations, OpenRouter credentials and AI budget. Locations are ready from the valid saved destination model, including the initial Germany remote default; no extra confirmation is invented. CV and target-role readiness, saved-key presence, positive run allowance and remaining monthly allowance govern the generation button. Existing server admission, setup completion, active-task, daily limit, ownership, CSRF, budget and stale-plan checks remain authoritative. A saved credential is labelled Saved, without implying provider verification or available provider credits.

Keep experience, skills, education, collection preferences, search notes and posting age optional. Empty additions and default preferences never block generation. A separate disclosure links optional vacancy-review/ranking settings and states that changing those does not require new role queries. Render real disabled native checkboxes with readable states and separate, keyboard-accessible links. Users change the source sections; they cannot manually tick completion.

Posting age and the related fresh-priority window are edited together in Search preferences. The checklist links directly to that section. Queue settings retain allocation of the older/want-to-apply share and show a read-only age summary linking to Search preferences. Search-section saves own the two age fields; connection saves cannot overwrite them. Existing 1–365-day bounds, fresh-window ordering, stored values, frozen runs and generation/evaluation hash behavior remain unchanged. This relocation needs no additional schema migration.

Compare each customization section with the latest completed or partial generation that produced a draft, regardless of the historical draft currently being viewed. Show Changed or Unchanged, or explain that no generation exists yet. Queued, failed, cancelled and interrupted attempts never replace that baseline. CV comparison uses the frozen text hash, never file metadata or ciphertext. Generation inputs follow the existing generation hash representation, including ordered collection lists; destination order is normalized independently because locations do not require regenerating role queries. No new private snapshot store, provider request, prompt or paid cache-key change is introduced. Current key/budget availability is checked live, without credential comparisons.

Migration `002_search_initialization.sql` adds the owner-scoped `workspace_state.search_initialized` flag. An explicit manual plan save, private preset application or generated-draft application sets it atomically with the plan change, including idempotent application of an identical plan. Generating, previewing, editing profile fields or saving a preset alone does not set it. Upgrade preserves non-stock plans and plans with previous collection/pipeline intents; an untouched stock query without such evidence stays uninitialized. Frozen settings and historical results are unchanged, and existing workspace state is preserved.

Overview shows a restrained warning card linking directly to `/searches#search-customization` until a personal plan has been chosen. Initial query summaries say Default rather than Active. Once initialized, deliberately paused plans remain paused and do not become first-time setup warnings. Existing default collection behavior and independent CLI behavior are preserved; the flag controls presentation, not worker admission.

## Consequences

New users can follow the required checklist and unlock explicit generation without filling optional fields. Existing users can see section-level changes while their active search remains unchanged until they deliberately replace it. The checklist follows the existing semantic palette, uses two columns on wide screens and stacks on narrow screens, with native forms and no browser persistence.

Extends [0065](0065-profile-first-search-setup.md), replacing its unavailable-generation link with the checklist. Generation → Preview → Use this search and the Advanced editing workflow remain intact.

Verification: [focused checklist report](../../reports/search-checklist-verification-2026-11-18.md).
