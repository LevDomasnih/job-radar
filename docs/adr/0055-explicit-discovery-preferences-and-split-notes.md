# 0055: Explicit discovery preferences and separate search/filtering notes

- Status: Accepted

Generator model choice superseded by [0072](0072-sol-search-generation.md).
- Date: 2026-11-16
- Supersedes: location inference and three-query limit in [0054](0054-profile-based-search-suggestions.md); attendance ownership in [0052](0052-focused-preferences-and-education.md); additional profile context naming in [0045](0045-profile-experience-and-expectations.md).

## Context

Location editing, query-location ownership and location-change regeneration are superseded by [0058](0058-shared-location-arrangements.md). Existing formats and snapshots remain readable.

A profile cannot define collection well without explicit locations, attendance, employment and language choices. Three generated queries can be insufficient for multiple locations or related disciplines. Inferring preferences from existing queries makes it difficult to correct the setup. Review guidance must not silently become query-generation guidance.

## Decision

Keep one active setup with up to ten queries. Location preferences holds one to five rules, each choosing countries, cities, one region or anywhere, plus optional attendance modes. Geography facets are alternatives in Freehire; compile only the selected facet, never combine a city and country intending an intersection. Remote tags do not prove hiring eligibility. Home country remains separate candidate context. Without saved preferences, display and use home-country collection with any attendance; do not infer preferences from active queries.

Add Search preferences for employment types, posting languages, working languages, breadth and search notes. Empty source-filter selections mean unrestricted collection. Posting language is the language of the advert, not the required working language. Explicit employment/posting-language filters can omit missing source tags; disclose that consequence. Relocation and visa sponsorship needs are bounded review context, not hard source filters. Search breadth guides title coverage rather than changing ranking or spending limits.

Replace `profile_notes` with `filtering_notes` in Your profile. Only job screening/text evaluation receives those notes. Only the search generator receives `search_notes`. Both use relevant shared profile/location context; generator inputs still exclude pay, products, education, company notes and credentials. Migration 030 moves old current profile notes into filtering notes and initializes search notes without altering other fields, historical run/settings snapshots, ciphertext, usage or schedules. Historical Settings reads accept the exact retired alias, while new serialization removes it. Evaluator 3.8/screening 2.8 mark earlier semantics stale without making requests. Search notes, breadth and posting-language choices do not enter paid job-evaluation keys.

The generator produces validated role/title groups only. Server code combines every group with the saved location rules and applies selected employment/posting-language filters exactly. Bound the role schema by `floor(10 / location_count)`, reject overflow and duplicates, and normally request two to six final queries without padding. Retain the existing explicit paid action, one provider request, budget reservation, fixed endpoints, 180-second task deadline, source validation, private drafts and explicit revision-checked Apply. New generator fingerprints make older drafts stale; legacy version-one drafts remain readable/editable. Saving preferences never rewrites active queries or starts work. Manual query editing and private presets preserve all new filters.

Preview at most three positions for each of at most ten queries. Hash source slugs to show distinct sampled positions and each sample's additional/overlapping positions. These counts describe samples only. During actual ingestion, record distinct retrieved positions and additional/overlapping positions relative to earlier queries in the same invocation. Count a position once per query across newest/backfill pages; update counters with the page transaction, and preserve older history without those fields. These ordered contributions are not a market-recall estimate or a guarantee of relevant results.

## Consequences

- Users can guide search generation without learning API syntax; JSON and concrete requests remain inspectable.
- Location rules multiply title groups. Five rules allow at most two role groups; combine compatible areas or modes when appropriate.
- More queries may use more collection requests under existing per-query limits. Evaluation count and spending limits remain unchanged.
- Source metadata can be missing, incorrect or ambiguous. Unsupported filters fail visibly; there is no silent broadening, promised complete coverage or inferred visa eligibility.
- Existing active plans stay intact until the user explicitly saves or applies a replacement. Notes and credentials remain private to their owner.

The separate posting/working language editor is superseded by [0061](0061-shared-working-and-posting-languages.md); other safeguards remain applicable.
