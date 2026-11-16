# 0064: Direct CV upload and in-place criterion switches

Status: Accepted

Date: 2026-11-16

## Context

Choosing or dropping a CV still required a second Upload/Replace button. Criterion switches performed native POST navigation, unnecessarily replacing the whole page and losing open editors or requiring draft-discard confirmation.

## Decision

With JavaScript, selecting or dropping one valid PDF/DOCX submits the existing upload form immediately. Hide its redundant submit button, show Processing CV, prevent duplicate submission and retain native browser/server validation. Without JavaScript the Upload/Replace button remains. Upload completion/errors continue through the existing native response; no parser, encryption, size/concurrency/revision guard, original-file access or AI behavior changes.

Change the criterion disclosure to **Edit**. Enhance only switch submissions with a bounded same-origin POST to their existing CSRF/origin/owner-protected endpoint. Its optional JSON response contains only the committed criterion state plus owner and UI revision. Verify those fields before updating the same card, accessible state and next desired action. Preserve editor drafts, focus, scroll and ordinary no-JavaScript POST behavior.

Keep the last confirmed state while saving and suppress repeated activation. After a missing, rejected or mismatched response, show a reload action and prevent replay until a fresh GET; the request may have committed even if its response was lost. Never automatically resubmit. Invalidate intent prefetches around mutation, cancel a superseded pending view request and wait for pending switch submissions before reading the next view. Private responses remain no-store; use no browser persistence.

## Consequences

CV selection becomes one action, while a criterion switch changes only its own control. Native fallbacks and actual upload/security error handling remain available. Draft editing does not interfere with the separate switch, and later rule saves retain its current server state. No database migration, pipeline launch, provider request or notification is introduced.

Supersedes the native-navigation-only switch interaction and Edit rules wording in [0063](0063-clear-criterion-cards-and-switches.md), and the explicit second upload action in [0056](0056-private-cv-and-profile-enrichment.md)/[0057](0057-simple-cv-profile-and-navigation.md). Their security, profile and criterion contracts remain in force.
