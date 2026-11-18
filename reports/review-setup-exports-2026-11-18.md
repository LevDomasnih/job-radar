# Focused review: setup, overview and private exports

Date: 2026-11-18. Reviewed by the current Codex agent using the existing ChatGPT subscription. This is a focused self-review of the combined requested changes, not an independent or whole-codebase audit. Exact final-head attestation is recorded separately in the PR.

## Scope

Reviewed routes, session/owner admission, navigation/prefetch allowlists, explicit export projections and read snapshots, discovery membership, current result selection, application history and source search setup/compiler behavior. Reviewed the design-system palette, responsive guide/Overview/Export presentation and current documentation. No production-private payloads or paid/live source requests were used for review.

## Findings resolved

- Overview showed fifteen configuration rows even for one missing key. Missing linked checkboxes now lead; ready/default/optional settings collapse in a native disclosure. The warning disappears at readiness.
- How it works was long undifferentiated prose. It now uses six numbered responsive cards, an ochre process summary, a visible Overview action and a peach paid-work notice. Export has an ochre private-download explanation. Routine controls/navigation remain neutral; ready checklist states use sage and incomplete states peach.
- The retained combined export scanned every company note once per job. Notes are now grouped by company once; output/ownership semantics are unchanged.
- Prior export tests used a vacancy shared by both accounts. New adversarial coverage adds another owner's exclusive vacancy, notes and application timeline, attempts to inject owner/job/run IDs and SQL text via query parameters, and a deliberately inconsistent cross-owner cost row. Even administrator export remains limited to the signed-in account.

- Full PR browser CI found six older Inbox scenarios that still assumed default login lands in Inbox. Updated them to verify Overview first and explicitly navigate to Inbox before inspecting job cards. Application behavior and all data paths remain unchanged by this follow-up.

## Query and safety conclusions

Export SQL uses bound owner predicates, including the usage aggregate before joining run IDs. It selects no frozen settings, credentials, CV ciphertext/original files or delivery payloads. Company/position notes are independently owner-filtered; complete application events are loaded with owner and job. Job membership uses owner-bound discoveries/private activity/current results rather than the global source corpus. Download routes are native no-store JSON attachments and excluded from HTML navigation/prefetch; current sessions remain required. SQL plan inspection confirms owner indexes on notes/position state, runs and usage. Complete downloads intentionally have no UI pagination truncation.

Role search/source query and generation behavior is unchanged: activation remains explicit, preset/profile/manual drafts do not run collection, frozen location/language constraints compile independently, and generation budgets/semantic keys/worker guards remain intact. Existing focused search/compiler tests provide regression evidence; no provider or source request was made by review.

## Verification

Final affected tests/browser evidence and PR CI are recorded in the exact-head attestation. Reuse prior reports only for unchanged paths and inputs. Scope excludes the separately open sign-in layout PR and its benchmark-only follow-up. No schema migration or infrastructure change is required.
