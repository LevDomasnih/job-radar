# 0062: Location fit without relocation or visa preferences

Status: Accepted

Date: 2026-11-16

## Context

A separate relocation question is redundant when someone selects a place they want to work: choosing hybrid work in London already expresses willingness to work there. Per-country sponsorship further complicates a small discovery app. The user wants employers to handle immigration/work-authorization checks rather than making these inputs mandatory for matching.

## Decision

The Location preferences editor contains current residence, destination countries/optional cities with Remote/Hybrid/Office, optional excluded remote work countries and optional notes. Remove relocation radios, the sponsorship section and its synchronization/template/styles. Selecting a destination expresses willingness to work there; remote still means physically working from that destination. Selecting a foreign hybrid/office place implies willingness to move as needed, without a separate relocation-benefit or legal-permission claim.

Editor version 4 explicitly saves `location_setup.simple_destinations=true`. Default AI review compares actual permitted work locations, attendance/timezone and work-country restrictions against any one destination. It does not assess immigration, visa sponsorship, work authorization, relocation willingness or employer relocation benefits, and missing such information cannot itself cause unknown/unmet default location findings. Employer checks remain outside this default matching scope. Enabled custom criteria remain user instructions; never overwrite custom or disabled criteria. Rename only the exact untouched built-in Hiring eligibility criterion to Location fit and replace its default instructions accordingly. Mandatory human-language uncertainty remains reviewable through that criterion.

Both paid contexts include `location_policy_version=2` and exclude all retired relocation/sponsorship fields. New-policy changes invalidate screening/final keys; retired-field changes do not. Collection queries/source identities and generator profile hashes are unchanged for the same destinations. No source filter or external request is added.

Preserve older stored models, history and frozen queued settings. New controls are absent on GET without writing data. If old explicit relocation/visa constraints exist, show a one-time Save notice so their continuing legacy meaning is not hidden. A valid explicit Save adopts the simpler policy and clears retired destination values from current settings; it does not rewrite queued/completed runs or private credentials. Reject old editor saves after version-4 adoption. Keep legacy parser/wire fields for historical compatibility. No SQL migration or automatic run, generation, charge or notification occurs.

Retain existing country/city validation, native editing fallback, bounded lookup, 101 destinations/50 places per physical mode/50 remote exclusions, owner/CSRF/origin/transaction protection, actual-byte request bounds, unsaved navigation and versioned assets.

## Consequences

The user selects where and how they want to work, without repeating willingness to relocate or supplying immigration details. Job Radar does not guarantee that an employer will check legal eligibility before any particular application stage. Unknown advertised work-location/attendance and language requirements still need human review. Historical snapshots preserve the previous policy; existing users save Location preferences once to adopt the simplified review.

Supersedes the relocation/sponsorship editor and default review policy in [0060](0060-destinations-and-country-sponsorship.md), retaining its destination/source/privacy safeguards.
