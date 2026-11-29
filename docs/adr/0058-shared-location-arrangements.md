# 0058: Shared location arrangements

- Status: Superseded in editor/remote discovery by [0059](0059-base-and-office-location-editor.md); collection/snapshot safeguards retained
- Date: 2026-11-16
- Supersedes: location-rule editing and the regeneration/apply requirement for location changes in [0055](0055-explicit-discovery-preferences-and-split-notes.md); extends [0057](0057-simple-cv-profile-and-navigation.md).

## Context

Users need to express remote worldwide plus hybrid/office in selected cities or countries without understanding source filters. The old rule builder separates countries from cities and updates AI review before collection, requiring query regeneration for a location change.

## Decision

Location preferences uses Work from (a named base country), enabled Remote/Hybrid/Office arrangements and searchable place lists. Hybrid and Office may share places or use separate lists. Places within an arrangement and enabled arrangements are alternatives. Worldwide is explicit; unchecking every arrangement is invalid. Keep relocation/sponsorship under an optional disclosure and existing location notes unchanged.

Use a bounded `location_setup` settings object. Country names come from the bundled public-domain IANA tzdb ISO table, with common display-name aliases. Authenticated city suggestions use only public `GET /geo/cities` on the fixed Freehire origin: four total concurrent requests, one per owner, 60 admitted requests/owner/minute, a four-second total timeout and 64 KiB reply cap, no retries/redirects/provider tokens. Validate every returned city/country and render via native option text. Debounce/abort browser requests; local country choices/manual city entry remain usable when the source is empty, malformed, slow or unavailable. Bound all lists/text; server validation remains authoritative, including native forms.

On explicit successful location save, the next queued run uses that policy for both collection and review. Existing role queries are not regenerated or rewritten. For an unconfigured legacy CLI account, capture the existing dashboard default queries/categories/levels as its first personal role plan and retain its former visible pool. Preserve country, city, region and attendance settings in historical JSON and old queued runs. No SQL migration or automatic conversion happens on deployment/GET.

After adoption, Search setup/presets describe role queries; old per-query geography/attendance no longer overrides shared preferences. Deduplicate legacy geographic copies without losing enabled copies. At run time combine each role with at most three distinct arrangement/place groups, merging Hybrid/Office when equal: at most 30 source searches for ten role queries. Countries/cities/regions form one geographic OR group. Do not add a city's country as a country-wide alternative. Keep qualified-city country context for AI disambiguation. When all three modes share the same places, omit the attendance facet to retain unspecified tags. Other missing source tags can still reduce collection recall; no completeness guarantee is made.

Version-three generated drafts store role queries rather than geographic copies. Location/base-country/location-note changes do not stale those drafts or need a new paid generation. Review keys still include the effective enabled arrangements and base country; disabled-place edits and UI-only sharing choices do not affect them. Old formats/drafts remain readable/editable. Preview checks one representative arrangement per role, at most ten reads, using the task's frozen settings; the UI states that full runs cover all enabled arrangements with the current policy. Saving preferences or applying existing roles never implicitly generates a draft.

Each manual/bot/scheduled run already freezes complete settings when enqueued. Compile source queries exclusively from that snapshot, not from later settings. Source identities include effective filters and owner identity, keeping cursor histories isolated. Review sees the same snapshot and interprets locations through enabled criteria. Remote worldwide is broad discovery, not permission to work from the base country. Employer HQ, source tags and relocation willingness do not establish hiring/legal eligibility; missing/contradictory evidence stays unknown for human review. Preserve explicit equivalent/alternative handling and separately configured evidenced automatic exclusion.

## Consequences

- One location edit affects the next run without spending on role regeneration or changing an already queued run.
- Existing accounts, role presets, paid history, credentials and source data remain intact. Legacy behavior stays available until explicit adoption.
- Source lookup failures do not block preference editing or silently broaden collection. Unknown/manual city names can legitimately yield no positions. City-name collisions may need review against the stored country qualifier.
- More enabled arrangements may require more bounded/paced source requests; evaluation count and AI spending limits remain unchanged.
- Older binaries cannot read newly saved settings fields. Preserve the database/key and fix forward; do not delete fields or automatically downgrade data to roll back.

Source contract: [Freehire API filtering and city autocomplete](https://freehire.me/docs/api), [OpenAPI](https://freehire.me/openapi.yaml), checked 2026-11-16. Geographic facets are documented as a single OR group, not an intersection.
