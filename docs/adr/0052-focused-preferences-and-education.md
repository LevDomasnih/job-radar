# 0052: Focused preferences and education context

Status: Accepted. Search-menu naming and additional preferences extended by [0053](0053-soft-product-review-and-equity-preference.md); attendance ownership superseded by [0055](0055-explicit-discovery-preferences-and-split-notes.md); profile subpages/CV setup superseded by [0056](0056-private-cv-and-profile-enrichment.md). Partially supersedes the combined preference/form layout in [0045](0045-profile-experience-and-expectations.md). Extends [0047](0047-private-default-and-custom-criteria.md) and [0048](0048-task-focused-workspace-navigation.md).

Date: 2026-11-15

## Context

Structured education editing is superseded by [0057](0057-simple-cv-profile-and-navigation.md); the optional criterion and legacy snapshots remain supported.

The Preferences & weights page combined unrelated settings in one long form. Location/attendance hints duplicated discovery controls, and a profile save could reset omitted evidence-coverage settings. Education was missing from both the profile and available evaluation defaults.

## Decision

- Keep Search customization secondary to the daily job-search workspace. Its ordered links are Your profile, Location preferences, Compensation, Product preferences, Ranking weights, Evaluation criteria and Discovery searches. Use distinct local icons and the existing responsive disclosure/native navigation.
- Keep `/preferences` for Your profile. Add `/preferences/location`, `/preferences/compensation`, `/preferences/products` and `/weights` as authenticated, progressively navigable pages with one topic and one native save each. Update the criteria weights link. Remove the old in-form Discovery searches/Evaluation criteria shortcuts. Preserve existing type sizes and controls.
- Your profile collects current title, experience, desired work, optional additional context and optional education. Move the existing `work_preferences` text unchanged to Location preferences as Location notes, alongside country. Its prompt covers cities, commuting, travel and relocation. Do not add remote/hybrid/office selectors: discovery searches already owns those collection choices. Do not attempt to rewrite mixed legacy text automatically.
- Each page merges only its field allowlist into the owner's latest settings under a short write transaction. Weights save only current rating weights and evidence coverage. Omitted fields retain their saved values; explicit empty optional fields clear them. Unrelated profile, criteria, source searches, spending limits, credentials and admission state stay intact. Errors redisplay escaped drafts in the correct section. No save starts work, sends notifications or changes frozen run settings.
- Add bounded optional free text for `education` (qualifications/training, 2,000 characters), `education_institutions`, `education_focus` and `education_interests` (1,000 each). The shared onboarding/profile education disclosure opens when populated. Education does not require standardized degree, grade or career-level lists.
- Add Education requirements (`education_fit`) as an optional disabled default requirement. Existing saved criterion lists are never amended by a read/deployment; their owners can enable the catalog entry explicitly. Enabling affects new runs and preserves all customizations. Compare only stated mandatory requirements against supplied qualifications; honor equivalent experience/alternatives. Missing or ambiguous evidence remains unknown. Interests/focus are context, not credentials. University prestige cannot establish suitability or ability.
- Both AI stages receive populated education context. Nonempty education fields enter their existing independent semantic keys; blank fields do not invalidate paid results for unchanged profiles. No global evaluator-version bump is needed: altered instructions are conditional on the newly hashed input. Location notes saved independently also enter legacy-profile keys/context, without forcing profile conversion; deterministic geography cannot decide their suitability. Weights retain local-only rescoring. Past results, settings snapshots and ledger entries remain intact.

## Consequences

Users edit small, focused forms and do not have to revisit unrelated settings. Education remains optional and private, with no automatic exclusion or university ranking added by default. The UI does not guarantee the truth of posting claims. There is no SQL migration, additional provider request, dependency or external service. Existing data/keys remain in place. `/preferences` remains a valid profile destination; former weights links now target `/weights`.

Current scoring defaults and the separate language/optional education checks are refined by [0066](0066-known-evidence-ranking-and-default-checks.md); archived snapshots retain their original policy.
