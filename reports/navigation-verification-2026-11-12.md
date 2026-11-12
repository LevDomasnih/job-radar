# Workspace navigation verification

Date: 2026-11-12. Base: `f5ab4519283a5a0d501e065ff2b7b9fbbea3f33f`.

## Problem and change

Workspace links previously created a new document on each click, reloading uncached CSS/scripts. The font-loading fix prevented repeated font swaps but retained that architecture. The new enhancement keeps the shell and assets, fetching server-rendered view content and preserving ordinary URLs/native fallbacks. Intent prefetch can prepare inbox tabs and stable sections; before using it, a CSRF-protected context POST authenticates the current session and UI revision.

## Controlled comparison

One synthetic administrator, 232 synthetic vacancies, Chromium at 1440px, 80ms added per HTTP request and 650ms pointer intent before selecting each of six sidebar destinations. The baseline uses the previous `app.js`; both phases otherwise use the same server-rendered pages. Each phase starts in a fresh browser context and loads the initial page before measurement. The six destinations are criteria, preferences, connections, inbox, companies and runs. Runs intentionally loads fresh. Timings include automation overhead and vary by machine/network; these are not production guarantees.

| Observation across six transitions | Before | After |
| --- | ---: | ---: |
| Median click to ready view | 310.6ms | 170.1ms |
| Document navigation requests | 6 | 0 |
| CSS/JavaScript requests | 18 | 0 |
| Total requests, including prefetch/context | 42 | 12 |

[Raw measurements](navigation-verification-2026-11-12.json). An earlier local HTTP-only sample of the same vacancy count returned typical workspace pages in approximately 20–210ms, before simulated latency and browser overhead.

## Verification and limits

New checks cover protected prefetch/context semantics, phone/desktop shell/history/filter persistence, mounted controls and unsaved-change confirmation, delayed-render prefetch, cross-account cookies, rapid navigation and edits made in flight, failed requests/retry, expired authentication, a changed asset revision and JavaScript disabled. Prefetch cannot renew activity or remember filters; context writes require current CSRF and origin and affect only the authenticated owner's inbox context. Invalid destinations, forged owners and a different session's CSRF are rejected. No provider calls or processing runs occur.

Existing session, native quick-status/save, inline error, polling, full dashboard and normal/delayed/unavailable-font checks supplement this coverage. Expectations that relied on document-navigation auto-wait now wait for the target view. A phone test's pre-existing first-viewport assumption was changed to verify the job remains reachable at the already-adopted readable font size. Optional fallback fonts remain stable across enhanced views; a fresh document uses cached custom weights.

Local results: **8 new checks and 18 existing focused checks passed**, reusing unchanged successful cases after targeted fixes and rerunning affected paths. A follow-up request-cancellation check verifies that dismissing a newer navigation also cancels an earlier request, preserving edits made while it was loading. The branch Compose stack builds from `.env.example` with disabled bootstrap and separate empty data on loopback port 8823; both services are healthy. The packaged health endpoint and immutable WOFF2 response headers are correct.

Private HTML stays `no-store`; at most one unused prefetch is held in memory for five seconds, with no browser-storage cache or draft persistence. Fresh views and the context proof still require network time. Mutation forms may reload. This comparison is limited to Chromium and synthetic local data, not an exhaustive accessibility or production latency audit. Full offline tests, packaging and Compose validation run in required PR CI.
