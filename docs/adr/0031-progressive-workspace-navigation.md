# 0031: Progressive navigation within the workspace

Status: Accepted. Read performance and intent timing extended by [0046](0046-fast-workspace-reads.md). Extends [0007](0007-python-dashboard-and-private-compose.md), [0026](0026-everyday-workflows.md) and [0030](0030-stable-font-loading.md).

Date: 2026-11-12

## Context

Sidebar links, opportunity views and filters previously replaced the entire document. Each navigation reloaded uncached CSS/scripts and rebuilt the application chrome. Font caching prevented a font swap but did not change this navigation model. A local 232-job sample rendered pages in approximately 20–210ms before network and document-loading overhead.

## Decision

- Keep FastAPI/Jinja, normal URLs and existing server-rendered pages. Enhance known same-origin workspace links and GET forms with fetch: replace main content, update title/breadcrumb/selection and keep sidebar/styles/scripts alive. Native mutation forms, authentication, exports/JSON, downloads, external/modified links and no-JavaScript browsing retain normal navigation. No framework, dependency or build pipeline is introduced.
- Prefetch on pointer/keyboard intent for inbox tabs and stable workspace sections. Hold at most one unused HTML response for five seconds in memory, clearing it on submission, hiding or leaving. Honor Save-Data. Exclude account/admin/setup and run state. Never write private HTML or drafts into browser storage, service workers or the HTTP cache.
- Prefetch does not renew activity or remember inbox filters. Actual use first makes a small CSRF/origin-protected POST to `/navigation/context`. Authenticate the current cookie, validate the destination, remember an actual inbox selection and return current owner/UI revision. This prevents displaying a prefetch after a different session/account signs in or authentication expires. All mutations remain server-authorized.
- Mark responses with current owner and UI revision derived from local JS/CSS/base-template bytes. Owner changes, invalid proof, expired authentication and revision changes fall back to a document load, updating deployed assets and account/navigation controls together.
- Preserve Back/Forward, scroll, fragment targets, focus, mobile menus and unsaved-change confirmation, including edits made during a request. Abort superseded navigation and old refreshes. Reinitialize mounted controls without duplicate listeners. Keep the current view/drafts on network failure with an explicit retry.

## Consequences

Sidebar expansion across navigation and full document loads is specified in [0086](0086-preserved-sidebar-menu-state.md). Only fixed disclosure preferences use owner-bound tab storage; private content remains excluded.

View changes reuse the loaded interface/assets. Prefetched views still require a small authenticated round trip; fresh views retain their server/network time. This does not promise zero latency or offline operation. Mutations may reload the document. Optional fonts retain their first document's choice across enhanced views; a slow cold visit can keep fallback typography until the next normal document load. Private responses stay `no-store`; navigation introduces no provider calls, processing runs or migrations.

Browser coverage includes phone/desktop navigation, filters/history/unsaved forms, delayed-render prefetch, account changes, expired sessions, rapid clicks, network failure, revision changes and disabled JavaScript. Existing session, workflow, polling and font checks remain relevant. [Measured comparison](../../reports/navigation-verification-2026-11-12.md).
