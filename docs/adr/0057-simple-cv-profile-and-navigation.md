# 0057: Simple CV profile and navigation

- Status: Accepted
- Date: 2026-11-16
- Supersedes: the current-title editor, structured education editor and profile ordering in [0056](0056-private-cv-and-profile-enrichment.md) and [0052](0052-focused-preferences-and-education.md).

## Context

The CV already describes current work and education. Repeating these in several fields adds maintenance and can contradict an up-to-date CV. Repeated buttons to other settings duplicate the sidebar/tabs, while stacked upload borders make a simple file action visually complicated.

## Decision

Order Your profile as CV, Target role, Additional experience, Additional skills, Additional education and Filtering notes. Remove the current-title field from the new editor. CV profiles omit the legacy separate title from both generation and review inputs; preserve its stored value and version-one/two behavior for compatibility.

Additional education is one optional free-form textarea, up to 6,000 characters, using the existing `education` key. Display old qualifications, institutions, focus and interests together without a GET write. An explicit education save consolidates that visible text and clears retired structured additions under the existing section transaction. Invalid submissions roll back. Normalize the same text for CV-profile AI/hash inputs so consolidation alone does not invalidate paid evaluations or search drafts. Historical and queued settings remain untouched. No SQL migration is required.

AI review reads education from the already-supplied CV plus optional additions. Generation may use additional education to find relevant title variants, never as a mandatory degree/credential filter. No separate extraction call or editable CV-derived education database is added. Missing qualifications remain unknown, interests are not credentials, equivalent experience is respected and institution prestige is not scored. Education requirements remains an optional, disabled-by-default criterion.

Use the sidebar and tabs for section navigation. Remove duplicated cross-section buttons from profile/settings, criteria, search setup, connection tabs, application detail and empty notes pages. Keep actual mutation buttons, pagination, filters, authentication/recovery and specific run/result links. A blocked action may retain a short recovery status/link. Search generation stays an explicit action on Search setup.

Flatten the CV control to one drop area with an unboxed native file input; remove its outer card and redundant private badge/heading. Keep the upload/replace/remove actions, format limits, extracted-text preview, privacy consequence, native file picker and drag/drop behavior. All existing encryption, upload validation, parser isolation and CSRF/revision protections remain in force.

## Consequences

- CV supplies the baseline; optional additions describe only what it leaves out.
- Users navigate once through consistent menus and see fewer competing actions.
- Legacy profile values and run snapshots remain readable; CV-based semantic changes affect future review only, without launching work or rewriting active searches.
- This does not verify the truth or completeness of CV or posting claims, infer credentials or add paid extraction on upload.
