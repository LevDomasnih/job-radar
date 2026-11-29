# 0050: Simple notes and Applied in Tracking

Status: Accepted; shortlist/Inbox changes superseded by [0051](0051-position-activity-and-single-shortlist.md). Supersedes the Applied destination and Metadata name in [0049](0049-separate-inbox-matches-and-tracking.md), and the editable company-library interface in [0017](0017-company-product-evidence-library.md) and [0022](0022-private-company-marks.md).

Date: 2026-11-15

## Context

Applied belongs with submitted applications. The company page still exposed products, review metrics, identity relationships and evidence forms left over from research. Users need private notes while considering and tracking a position, without maintaining a company database first.

## Decision

- Rename Inbox Matches to **Selected for you**; preserve its existing AI filter and ranking semantics. Matches has Want to apply and Ignored. Move Applied to the first/default Tracking tab, preserving the full submitted-application list, including progressed/closed records. In progress, Rejected, Ghosted, Offer and Insights remain available. Redirect old personal Applied links to Tracking and keep `/applications` compatible.
- Rename Metadata to **Notes**, containing Company notes and Position notes. Company notes lists only employers with the current user's notes. Add notes from any position or its company page. Do not populate a user's note library from the shared pool.
- Company notes are plain-text entries with add/edit/delete actions, timestamps and optimistic revisions. A note may contain one or several facts; source links, metrics, categories, expiry, products, labels and ratings are not required. New notes are private annotations and never enter AI prompts, score calculations or paid cache keys.
- Position notes use the existing private free-text field at every application stage. The Position notes page shows only positions with nonempty notes, with search and links back to editing. Saving a stale rendered note cannot overwrite a newer note. Preserve existing labels, corrections and explicit status controls.
- Show each employer's positions as a full-width horizontal card, with title/location, manual status, current assessment availability and an explicit Open position link. Stack card sections on narrow screens. Use “positions” in the web interface.
- Remove company relationships, identity, employer/product association and structured observation/product/marks editing routes/forms. Retain legacy tables, associations, source context, assessments and run/delivery snapshots for compatibility. Existing legacy associations remain read-only; no inferred merging or parent inheritance is introduced.
- Add migration 028's account-owned `company_notes` table and copy private company text, labels/ratings and sourced observations/products into ordinary notes. Keep original rows and credentials unchanged; exclude public automatic research. Existing position notes need no migration. The existing account-erasure mechanism includes the new owner table. Export includes private company notes alongside each position.
- Notes navigation retains native links/forms and enhanced navigation, owner authorization, CSRF/origin checks, bounded local return paths, cache privacy and data separation. Opening a note or position starts no automation.

## Consequences

Users can record company or position information immediately at any stage. Note lists stay small and intentional; companies without notes do not appear in the library. Existing content and application history remain intact, and legacy bookmarks reach the new Applied tab. New annotations do not change evaluation behavior.

[Verification](../../reports/simple-notes-verification-2026-11-15.md).
