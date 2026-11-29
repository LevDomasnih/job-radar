# Separate experience from expectations

Status: Accepted. Combined preference layout and profile work-preferences placement superseded by [0052](0052-focused-preferences-and-education.md); additional-context naming superseded by [0055](0055-explicit-discovery-preferences-and-split-notes.md); experience/skills editing and new-account setup superseded by [0056](0056-private-cv-and-profile-enrichment.md).

Date: 2026-11-14

## Context

Onboarding combined experience, desired roles and working preferences in one large text field. It also exposed fixed Senior/Staff/Tech Lead defaults. Titles and career ladders vary between companies; years of experience do not describe the work a person can do or wants next.

## Decision

Share one profile form between onboarding and Preferences. Collect **Experience & skills** and **Roles & work you want** as separate required descriptions. Offer optional **Current title**, **Work preferences** and **Additional context**. Keep nuanced alternatives, desired responsibilities and exclusions as bounded free text. Add no years-of-experience, grade or career-level picker. Keep country, annual salary target/currency and product interests separate.

Add optional fields to the existing settings JSON with explicit `profile_version=2` semantics. Keep `background` as the experience field so old mixed text survives unchanged. Reading old JSON defaults to version 1 and never rewrites stored profiles, queued configurations or historical snapshots. A short conversion notice asks existing users to move expectations/preferences themselves; do not infer or split their text with AI. New public registrations start with blank version-2 profiles and initial engineering searches without source career-tag restrictions. Existing discovery plans and saved presets stay intact.

Both Jev and the text model receive the separate fields. Desired roles/scope and working arrangements take precedence over mixed legacy text. Current title supplies context only, never an assumed next title or career ceiling. Compare advertised concrete responsibilities and skills without imposing years or a standardized ladder. Keep the unverified-posting policy and all cost, transport and retry bounds.

For version-2 profiles replace only the exact untouched built-in **Engineering scope and level** requirement with **Role fit**, and the exact untouched location instructions with a comparison against stated arrangements. Preserve criterion IDs, enabled flags and weights, and preserve every custom name/instruction/rubric. Original deterministic role/location rules cannot establish arbitrary personal scope or attendance preferences; their fallback stays unknown for structured profiles. Work-mode extraction remains descriptive. The legacy CLI/rules behavior is unchanged.

Saving is owner-scoped, CSRF/origin-protected and validates all profile values before persistence. Errors preserve safe drafts. Optional fields can be cleared. Missing a form marker cannot downgrade an already structured profile. Profile edits do not rewrite collection queries, run the pipeline, create credentials or send messages. Discovery searches continue to collect candidates; the profile and criteria determine fit. This extends the profile behavior in [0042](0042-personal-discovery-and-workspace-completion.md).

## Consequences

No SQL migration, provider call or new dependency is needed. Existing profiles, keys, history and queued settings remain intact on deployment. Existing users can reorganize their text at their next profile edit. New semantic profile fields enter both independent AI cache keys; weight changes remain free. Evaluator 3.7 and screening 2.7 mark earlier cache results stale for the updated prompt policy without deleting them or starting work. Generic profiles using rule-only screening need AI or manual assessment for personal scope/location conclusions. Discovery queries remain an explicit separate choice; free-form expectations are not silently translated into potentially misleading source queries.
