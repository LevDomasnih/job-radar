# 0060: Destination alternatives and country sponsorship

- Status: Accepted
- Date: 2026-11-16
- Supersedes: the global relocation/visa editor and base-only remote alternatives in [0059](0059-base-and-office-location-editor.md). Keeps [0058](0058-shared-location-arrangements.md) source/snapshot guards.

## Context

A user can need sponsorship in country A but not B, accept relocating to A for physical work and accept remote work only from B. Global controls mix these alternatives. Browser-native datalists also produce oversized unthemed popups, and semicolon input is hard to discover.

## Decision

Keep current residence separate from accepted destinations. Each destination has an explicit country, optional city, Remote from here / Hybrid / Office modes and Relocate here Yes / No / Unsure. Remote means the candidate physically works from that destination, not employer headquarters. Countries can appear in multiple city rows, but sponsorship is one country-keyed Required / Not needed / Unsure value, shared by all its rows. Never infer a requirement or immigration right from residence, nationality, willingness to move or an absence of metadata.

Extend the existing WorkLocations settings with optional destinations and sponsorship fields. On explicit version-three editor Save, validate/deduplicate destinations and derive existing collection arrangements: one worldwide remote group plus up to two physical groups with geographic OR, retaining qualified-city countries only as review context. Review receives complete destination alternatives, current residence and country sponsorship; it must satisfy one complete alternative without mixing mode/relocation/sponsorship from another. Old global fields remain historical compatibility data but do not enter new destination review inputs. Excluded remote work countries retain 0059's explicit-restriction meaning and never establish employer headquarters or veto an independent physical alternative. Missing/conflicting employer evidence stays unknown through enabled criteria. Update only the exact untouched built-in Hiring eligibility instructions on adoption, preserving custom/disabled criteria.

Freeze all settings at enqueue and include destination/relocation/active sponsorship in screening/final semantic keys. Role generation remains location-independent; unused country sponsorship does not change paid keys. Settings without destinations preserve old paid keys and queued/history behavior. GET/deployment/native row actions do not rewrite settings. Show a notice before adopting worldwide remote for an old limited search; convert old place/mode pairs and display legacy global values as the initial country/row choices. Old city/region/worldwide values without a specific country stay visible for explicit confirmation/removal instead of guessing a country. Reject stale old-editor saves after destination adoption. There is no SQL migration, implicit run, AI call, notification or source parameter for sponsorship/relocation.

Bound 101 destinations (up to the former 100 distinct physical places plus one remote base), 50 physical places/mode, 101 sponsorship countries and 50 remote exclusions. Each nonempty row needs a known country and work mode. Qualified cities must match their selected country. Reject duplicate place rows, country alias sponsorship conflicts and repeated sponsorship form values. The location route alone allows 900 form fields; an actual-byte 128,000-byte cap (also without a truthful Content-Length), CSRF/origin/owner checks and short section transactions remain intact.

Use local themed country comboboxes sorted by name, at most eight visible results with bounded scrolling, keyboard arrows/Enter/Escape, proper labels/ARIA, and removable exclusion chips. Country choices are bundled/offline; city choices reuse the fixed authenticated bounded Freehire endpoint and are filtered to the selected country. Debounce/abort requests and reject stale/disconnected replies. Missing suggestions remain manual entry; empty/loading/error messages are inline, not overlays that block the next control. All displayed strings use escaped markup or textContent. No private form state is stored in browser storage. Native text/checkbox/radio forms plus Add/Remove/update-country actions work without JavaScript. Synchronize radio groups without moving the focused node. Include the new local script in the workspace asset revision so old clients reload safely.

## Consequences

- Remote from B and relocating to A are represented directly, with country-specific sponsorship and shared city-country consistency.
- Relocation/visa preferences guide review of advertised claims; they are not legal verification or a guarantee of model accuracy/source completeness.
- Collection stays bounded and broad remote discovery can still include unsuitable or uncertain postings for review. Evaluation/spending limits and paid-retry policy are unchanged.
- Existing credentials, CVs, presets, history and queues are preserved. User confirmation is needed where old physical place data lacks a country. Older binaries cannot read newly adopted fields; preserve the key/data and fix forward.

Relocation/sponsorship controls and default review policy are superseded by [0062](0062-location-fit-without-relocation-or-visa.md). The destination/source/privacy safeguards and historical parsing remain applicable.
