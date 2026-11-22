# Web dashboard, UI design, controls and navigation

Read this guide before changing templates, CSS, fonts, JavaScript modules, routes, navigation, Overview, Inbox, Tracking views, or criterion/CV UI interactions.

## Key modules

- `src/job_radar/web/app.py`, `*_routes.py` — composition, middleware, dependencies and workflow-separated route modules (never add compatibility re-export modules).
- `src/job_radar/web/setup.py`, `search_setup.py`, `opportunities.py`, `criterion_cards.py`, `navigation.py` — read-only Overview checklist, `/how-it-works` guide, saved-plan descriptions, position-activity batches, presentation previews and validated local navigation.
- `src/job_radar/platform/workspace.py` — request-local private batches and owner-scoped, fingerprint-validated prepared reads.
- `src/job_radar/web/static/theme.css`, `app.css`, `fonts/`, `icons.svg` — neutral monochrome surfaces, semantic accent tokens, bundled OFL console fonts, local SVG icons.
- `src/job_radar/web/static/app.js`, `workspace-document.js`, `cv-upload.js`, `criterion-switch.js`, `live-regions.js`, `location-editor.js` — progressive enhancement modules; asset revisions must include every JS module.
- `src/job_radar/web/templates/_components.html` — decorative icons and presentation-only status/score color macros.
- `visuals/design-guide.md`, `visuals/reference.html` — visual system specification and local reference.

## Visual system, typography and font loading

- Follow [visuals/design-guide.md](../../visuals/design-guide.md) and [0070](../0070-restrained-semantic-color-accents.md): dark monochrome surfaces, local console fonts, white primary actions and restrained semantic accents (`theme.css` tokens, shared treatments in `app.css`): sage (positive), coral (negative), ochre (info/neutral closure), peach (human review/uncertainty).
- Color supplements explicit labels/numbers and never changes ranking semantics. Keep navigation, controls, routine work and application stages neutral; zeros muted; unknown scores gray and unscored; suppress headline score color for pending/stale/review states.
- Do not introduce CDNs or a frontend build pipeline.
- Typography ([0029](../0029-readable-typography-and-lightweight-checks.md)): shared `rem` scale — 16px body/controls, 14px minimum meaningful metadata, 17px descriptions at default root. Honor browser font preferences; verify narrow viewports and 200% text enlargement. Keep font licenses, mobile account/logout access, focus/skip navigation, responsive forms and independently scrolling tables.
- Font loading ([0030](../0030-stable-font-loading.md)): preload both bundled font weights with `font-display: optional`; cache only successful `GET`/`HEAD` responses for explicit content-hashed font paths. When font bytes change, update filenames, CSS, base preloads and the cache allowlist together. Never publicly cache private HTML, account/export responses, errors or cookie-setting responses. Check rendered glyphs before font readiness on cold/warm navigation and delayed/failed downloads.

## Uniform controls, auth screens and copy

- Controls ([0033](../0033-uniform-interface-controls.md)): shared `--control-*` tokens (`1rem/1.5` regular console font, `3rem` min height, shared padding/radius/gaps). State variants must never alter font weight or shrink dimensions. Preserve native `<select>`/`<input type="checkbox">` semantics, local decorative select chevron with forced-color fallback, full readable labels, multiline textareas and responsive wrapping. Verify geometry across representative pages and 200% enlargement.
- Signed-out auth screens ([0036](../0036-compact-mobile-authentication.md)): compact shared brand header and task heading; keep sign-in/sign-up/optional Google actions visible at common usable phone sizes without shrinking controls; use safe-area padding and natural overflow (never clip pages or weaken session policy for layout).
- Interface copy ([0037](../0037-concise-task-focused-interface-copy.md)): task headings and self-explanatory labels; avoid slogans, route captions, repeated subtitles and per-control tutorials. Retain actual status, error recovery, source attribution and short material consequences (spending, privacy, shared changes, session revocation, duplicate delivery); put long policy text in disclosures or docs. Copy edits must preserve form names/actions, validation, CSRF and consent controls.

## Workspace layout, Overview, Inbox and Tracking

- Navigation structure ([0051](../0051-position-activity-and-single-shortlist.md), [0079](../0079-how-it-works-address-and-single-column.md)):
  - Daily links: **Overview**, **Inbox**, **Want to Apply** and **Tracking**; Execution and Notes keep their groups; `/how-it-works` is the reusable guide (6 single-column cards).
  - `/matches` is the single explicit-selection shortlist route (no tabs or view picker).
  - Inbox tabs: **Selected for you by AI**, **Needs human review**, **Processed**, **Ignored**, **All positions**. AI tabs require current complete results; Processed uses one owner-scoped batch of persisted position activity (stale/preliminary evaluations, attempts, feedback, applications, run results — opening a position or adding a company-wide note does not count as processed). Show personal stage/outcome separately from AI results.
  - Posting locations ([0097](../0097-clean-location-display-and-fallbacks.md)): sanitize comma/placeholder artifacts (`clean_location`) and fall back to structured `countries`/`regions`/`work_mode` (`display_location`) after computing AI cache keys; omit `.job-location` on cards when unknown and show muted `Location not specified` only on the detail header.
- Overview ([0080](../0080-overview-workflow-sections.md), [0085](../0085-overview-pipeline-readiness.md), [0099](../0099-search-defaults-overview-processing-and-card-ux.md)):
  - Setup groups stack vertically; **Pipeline & budget** reports owner readiness/execution choice, holds, pending runs and failures (no shared worker badge).
  - Workflow sections show Inbox decision queues (**Selected for you by AI**, **Needs human review**) plus **In processing now** (jobs being evaluated in the owner's active run), **Want to Apply** and current open **Tracking** stages whose counts and owner-scoped destination links must agree. Keep bottom operational panels and setup checklist.
  - Position cards ([0099](../0099-search-defaults-overview-processing-and-card-ux.md), [0100](../0100-position-summary-fit-summary-and-card-alignment.md)): show green `Bonuses`/`Equity` tags only when `yes` (omit `Unknown`/`No` on cards); render `position_summary` untruncated on cards (falling back to legacy truncated `summary`); use CSS Grid `subgrid` on `.job-card` so `.job-tags` top edges align across a row while `.card-bottom` and `.quick-status` stay pinned at the bottom; clicking non-control card areas opens the position; card footers omit `Back to inbox` (kept on detail pages), and `/matches` cards show only `Mark applied` and `Ignore`. Detail/history/run views show **Posting summary** and **Posting fit**; `detail.html` places AI/personal tags under location, omits notes jump buttons and redundant `Mark applied`/`Update application` controls, and shows `Evaluate this job ↻` in `.assessment-meta` only when pending, stale, or retryable.
- Sidebar menu state ([0086](../0086-preserved-sidebar-menu-state.md)): preserve expanded sidebar groups and mobile More across enhanced/native navigation and saves in the same tab; open the active group without closing others. Store only fixed disclosure IDs/booleans + owner binding in bounded `sessionStorage`; clear on sign-out, ignore another owner's state and tolerate blocked/malformed storage. Never store private content or drafts in browser storage.

## Progressive enhancement, prepared reads and direct actions

- Progressive `GET` navigation ([0031](../0031-progressive-workspace-navigation.md), [0046](../0046-fast-workspace-reads.md)):
  - `GET /` and `GET /?reset=1` are strictly read-only (zero SQLite writes); saving Inbox filters uses CSRF-protected `POST /navigation/context` and clearing filters uses CSRF-protected `POST /inbox/reset`.
  - Update main region, document title and sidebar selection in place for known same-origin HTML workspace paths only; keep ordinary links and native mutation forms working without JS.
  - Intent prefetch holds at most one unused HTML response in memory for 5 seconds (never browser storage or HTTP cache) and must not renew session activity or remember inbox filters. Before displaying a prefetch, `POST` current CSRF + validated local destination to `/navigation/context` to recheck owner/UI revision, renew activity and remember inbox context. Account/session changes and asset revision mismatches require a full document load.
  - Preserve unsaved edits (dirty-form guards never write private form data to storage), history, scroll, focus, mobile controls and current-view-only polling; abort superseded navigation/stale refreshes; clear shared deadlines in `finally`.
  - Live regions (`live-regions.js`): refresh while preserving scroll and open evidence, pause while hidden or dirty, and resume on return ([0026](../0026-everyday-workflows.md)).
- Heavy `GET`/session SQLite reads run off the event loop with operation-owned connections (`platform/workspace.py`, [0046](../0046-fast-workspace-reads.md)). Prepared reads validate current actual-row fingerprints under a read snapshot, refresh time-dependent queue/retry/expiry state, stay bounded by entry and encoded-byte budgets, and never cache authorization, secrets or rendered private HTML. Full detail/export payloads retain source text.
- Direct CV upload & in-place criterion switches ([0063](../0063-clear-criterion-cards-and-switches.md), [0064](../0064-direct-cv-upload-and-in-place-switches.md)):
  - Choosing/dropping one valid CV submits once with progress while keeping the native upload button without JS.
  - Criterion cards show a name heading, accurate purpose preview (exact built-in summary or escaped bounded edited text), plain type/effect and one top-right accessible switch (position/ARIA + color, shared touch/focus/forced-color support, native fallback; no duplicate editor checkbox or Enabled tag).
  - Enhanced switches `POST` explicit desired state with owner/CSRF protection, validate JSON owner/UI/ID/state before patching the existing card, preserve drafts/focus/scroll, block duplicate pending submissions, stop replay after an unconfirmed response until a fresh read, invalidate intent prefetches and coordinate pending navigation.
- Location editor (`location-editor.js`): themed 8-result local country comboboxes, removable exclusion chips and bounded city API, with keyboard/native/manual fallbacks and zero browser persistence.
