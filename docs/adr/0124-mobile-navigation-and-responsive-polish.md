# 0124: Mobile navigation, responsive Inbox/Tracking ergonomics and settings polish

- **Status**: Accepted (refines mobile `More` persistence in [0086](0086-preserved-sidebar-menu-state.md))
- **Date**: 2026-11-29

## Context

Job Radar is designed primarily for desktop workflows, but daily job triage (Inbox, Job Detail, Want to Apply, Tracking) and occasional configuration edits are frequently performed on phones (`320px`–`430px` viewports). A Playwright mobile audit across 11 authenticated routes revealed several concrete friction points:

1. **Navigation chrome consumed ~31% of the mobile viewport** (`263px` tall header before `<h1>`), pushing the first Inbox posting card to `y = 889px` and the first Tracking card to `y = 790px` (below the `844px` fold).
2. **Stuck mobile drawer**: opening `More` expanded inline in document flow and persisted `more: true` across mobile navigations, so clicking any secondary link landed the user beneath a `~600px` open menu.
3. **Mobile layout & touch defects**:
   - `.detail-match` lacked `flex-shrink: 0` / `white-space: nowrap`, letting long titles crush `9.5 / 10 match` vertically on Job Detail.
   - `.filters > label` did not match JS-enhanced `.label-field-group` / `.date-field-group`, and Inbox stacked `Label` and `Sort` vertically while Tracking stacked `Applied from` and `Applied through` unconditionally above the cards.
   - Hover-only metadata (`.match-evidence` and `.budget-detail`) was hidden on touch devices (`hover: none`).
   - `.description` kept `max-height: 740px; overflow: auto` on mobile, creating a nested scroll trap.
   - CSS `subgrid` stayed active on 1-column cards (`<= 1000px`), and `.tabs` / `.profile-tabs` wrapped into 2–3 rows on narrow phones.
   - Several touch controls (`.note-history-trigger`, `.history-item-edit > summary`, `.date-clear`/`.date-toggle`) were below recommended mobile touch target sizes, and settings pages had no quick in-section sibling navigation or sticky mobile save bar.

## Decision

1. **Mobile navigation chrome (`<= 800px`, under `.enhanced`)**:
   - Render `.sidebar` as a slim `56px` sticky top bar (`brand` + `More` button; solid `#0b0b0b` without `backdrop-filter` so fixed descendants anchor to the viewport).
   - Pin `.primary-navigation` (Overview, Inbox, Want to Apply, Tracking) as a fixed bottom tab bar with safe-area padding and crisp 4-column layout.
   - Present `#secondary-navigation` as a full-height overlay drawer (`top: var(--mobile-bar-height, 56px)`, dynamically measured so `200%` text scaling never clips the top bar), moving `.sidebar-credit` inside `#secondary-navigation` so it stays at the bottom on desktop and inside the drawer on mobile.
   - Auto-close the mobile overlay drawer on link navigation and `Escape`, lock background scrolling (`body.menu-open`), display a subtle `.has-active` indicator dot on `More` when viewing a secondary route, and stop persisting `more: true` across mobile reloads (preserving desktop accordion group state in `sessionStorage` as before).
   - Keep the stacked no-JS fallback completely intact when `.enhanced` is absent.

2. **Mobile Inbox, Job Detail, and Tracking ergonomics**:
   - Keep single-column posting cards (`<= 1000px`) with `subgrid` disabled (`display: flex; grid-row: auto`) and equal-width 50/50 card actions.
   - On Inbox (`<= 800px`), hide the duplicate `.desktop-view-heading` above `<select>`, arrange `Label` and `Sort` side-by-side in a 2-column grid beneath the search bar, and show `.match-evidence` / `.budget-detail` by default on `@media (hover: none)`.
   - On Job Detail, protect `.detail-match` from crushing (`flex: 0 0 auto; white-space: nowrap`, stacking cleanly below `520px`) and remove the mobile `.description` scroll trap (`max-height: none; overflow: visible`).
   - On Tracking (`<= 800px`), render `.tabs` as a single horizontally scrollable strip (auto-scrolling the active tab into view), place `Add application` and `Want to apply →` in a 2-column row (`<= 600px`), collapse `Applied from` / `Applied through` behind a mobile `Dates` toggle button (auto-expanded when any date filter is active; desktop keeps `display: contents`), use a `2×2` `.stage-pills` grid + full-width `Close application` on `/tracking/{id}`, compact empty note editors (`5.5rem` / `6.5rem`), and left-align `.application-reference-links .text-button` / `.note-card-title .text-button`.

3. **Mobile settings ergonomics**:
   - Add a contextual `.mobile-section-nav` single-row pill strip (`min-height: 44px`) inside `<main>` for `customization` and `execution` pages (`<= 800px`), with active pill auto-scrolled into view and intent-prefetched.
   - Make `.form-footer` (and `.sticky-save`) stick cleanly above the bottom tab bar on mobile (`bottom: calc(56px + env(safe-area-inset-bottom))`) with a full-width primary submit button.
   - Frame `.destination-row` as distinct cards on mobile (`<= 600px`) with full-width `Add destination` and `Add criterion +` controls, and bump touch targets (`.note-history-trigger`, `.history-item-edit > summary`, `.profile-tabs a`, `.date-clear`/`.date-toggle`).

## Consequences

- Mobile header height drops from `263px` to `57px`; first Inbox posting card moves from `y = 889px` to `y = 522px` (`-367px`), and first Tracking card moves from `y = 790px` to `y = 417px` (`-373px`) on `390×844` viewports.
- Zero horizontal overflow (`scrollWidth <= innerWidth`) is maintained across `320px`, `360px`, `375px`, `390px`, and `1440px` viewports at both `100%` and `200%` root font size, with and without JavaScript.
- No frontend build pipeline, external assets, or server-side behavior changes are introduced.
