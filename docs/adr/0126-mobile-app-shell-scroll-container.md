# 0126: Mobile 100dvh app-shell scroll container

- Status: Accepted
- Date: 2026-12-01
- Supersedes the mobile window-scroll + bleed-skirt anchoring portion of [0125](0125-unified-notifications-setup-and-mobile-bar-stability.md).

## Context

In real-device testing on iOS 26 after `v0.4.0`:

1. **Telegram embedded browser (`SFSafariViewController` on iOS 26)**: iOS 26 overlays its floating Liquid Glass URL pill and bottom toolbar over the root scroll view's overflow area (`y < 0` and `y > innerHeight`). WebKit clips `position: fixed` elements and their overhanging `::before`/`::after` bleed skirts to the inner viewport bounds, so the skirts never masked the glass areas while normal document content scrolled directly behind both pills.
2. **Normal iOS Safari**: Swift momentum scrolling on the root window repeatedly collapsed/expanded Safari's bottom address bar, causing the nested `position: fixed` bottom bar (`.primary-navigation` with `transform: translate3d(0, 0, 0)` and a `160px` `::after` skirt) to flicker during fast scrolling.

## Decision

Switch JS-enhanced authenticated mobile viewports (`@media (max-width: 800px)`, `html.enhanced.has-workspace`) to a locked **`100dvh` flex app-shell scroll container**:

1. **Locked root viewport**: `html.enhanced.has-workspace` and its `body` use `height: 100dvh; overflow: hidden; overscroll-behavior: none; background: #0b0b0b;` so the root window never scrolls. Signed-out auth pages (`body.auth-page`) and no-JS pages remain normal document-scrolling layouts.
2. **Static top bar + clipped `.workspace` scroller + clean bottom tab bar**:
   - `.sidebar` is a normal `flex: 0 0 auto` header (`position: relative`) at the top of `body`, removing nested `position: fixed` layers and top bleed skirts.
   - `.workspace` is `flex: 1 1 auto; min-height: 0; overflow-y: auto; -webkit-overflow-scrolling: touch; overscroll-behavior-y: contain;` with `margin-bottom: var(--mobile-bottom-bar-height)` (synced via `ResizeObserver` on `.primary-navigation`), clipping all page content strictly between `.sidebar` and `.primary-navigation`.
   - `.primary-navigation` sits cleanly at `inset: auto 0 0 0` without `transform: translate3d` or `::after` overhang skirts; sticky `.form-footer` bars inside `.workspace` stick cleanly to `bottom: 0`.
3. **Keyboard & JS scroll integration**:
   - `syncKeyboardState()` continues toggling `body.keyboard-open` (hiding `.primary-navigation` and clearing `.workspace`'s bottom margin) and sets `--app-viewport-height` from `window.visualViewport.height` when the virtual keyboard shrinks the viewport.
   - Progressive navigation scroll restoration (`app.js`) and live-region updates (`live-regions.js`) read and restore `.workspace.scrollTop` when the mobile shell is active, and `.workspace` scroll closes floating date/label popovers.

## Consequences

- Page content can never bleed behind iOS 26 Telegram's top or bottom Liquid Glass chrome; both regions stay solid `#0b0b0b`.
- Normal iOS Safari and Android Chrome no longer resize toolbars mid-scroll or flicker `.primary-navigation` during swift scrolling.
- Intentional trade-off: native browser pull-to-refresh and auto-hiding the Safari URL bar on scroll do not trigger on authenticated mobile workspace pages because scrolling is contained inside `.workspace`.
