# 0059: Base location and office attendance editor

- Status: Editor/destination conditions superseded by [0060](0060-destinations-and-country-sponsorship.md); source and preservation safeguards retained
- Date: 2026-11-16
- Supersedes: the location editor and selected remote-posting geography in [0058](0058-shared-location-arrangements.md). Keeps its frozen collection/review contract and source protections.

## Context

Work from, Remote locations and separate Hybrid/Office lists mix the candidate's base with source posting filters. Users need to say “remote from Leipzig, Germany; hybrid or office in these places” without knowing the source API. Optional country exclusions need an explicit meaning rather than inferred employer headquarters.

## Decision

Use two questions: Where are you based? (named country and optional city), then Where would you attend an office? The first section has an explicit remote-work switch, worldwide discovery and optional excluded remote work countries. The second has one row per city/country with independent Hybrid and Office checkboxes. No physical places means remote only; remote can also be off for physical-only searches. Keep native Add/Remove POST actions without persistence and enhance them locally; maintain unsaved-edit protection, stable field identities, bounded autocomplete and no JavaScript fallback. Relocation, visa and free-form constraints stay collapsed. Show a plain-language summary and the next-run consequence.

Persist into the existing owner settings/WorkLocations object: add bounded optional base_city and remote_excluded_countries; retain the existing arrangement storage for compatibility. Up to 100 distinct office rows, at most 50 places per arrangement, cover old separate 50-place lists without loss. Each nonempty row requires a mode. Duplicate places are rejected. Country-qualified base cities must match the selected country; names remain user-supplied, not geocoding assertions. Countries/manual cities work offline. Legacy region/worldwide office values remain representable, although new suggestions emphasize cities/countries.

New editor saves explicitly adopt worldwide remote discovery. Show a notice before converting a previously limited remote search; GET, row editing and deployment do not change stored settings or queued work. Preserve existing physical place/mode pairs and notes. Old form submissions preserve new base-city/exclusion fields. No SQL migration, role-query regeneration, provider call or notification is added. Retain the original short owner/section transaction, CSRF/origin guards and queued snapshot. Increase only this route's form field cap to 450 to accommodate the bounded row list.

Base city and active remote exclusions enter both screening and final review context/semantic keys, but stay outside role generation. Blank fields preserve old keys; excluded-country order is canonical and exclusions are dormant when remote is disabled. Worldwide remote compilation and independent physical alternatives use the existing geographic union contract, at most three arrangement groups. No unsupported negative source filter is sent.

Excluded remote job countries means a posting explicitly restricted to work countries wholly within the selected exclusions cannot satisfy the remote alternative. A worldwide job or one explicitly permitting work from the candidate base country outside those exclusions is not rejected solely for another country tag or employer HQ. Do not infer headquarters. Missing/contradictory eligibility remains unknown for human review. Apply these preferences through the owner's enabled evaluation criteria and existing evidence rules; they never enable automatic exclusion or paid retry. Physical alternatives are independent. This is not an employer-nationality blocklist or a geolocation guarantee.

## Consequences

- Users express their location and attendance choices once; Hybrid and Office can differ by place without duplicated lists or a sharing control.
- Exclusions guide AI review, not an invented upstream filter; uncertain source data can still appear for human review. Headquarters-based exclusion would require another explicit contract and reliable company data.
- Deployment preserves legacy settings, paid caches for unchanged inputs, private presets/history/CVs/credentials and frozen runs. An explicit save may broaden a former restricted remote collection search to worldwide; evaluation count and spending limits still apply.
- Older binaries cannot read the additional populated settings fields. Preserve data/key and fix forward rather than automatically downgrading.
