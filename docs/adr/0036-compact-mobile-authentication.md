# 0036: Compact mobile authentication

Status: Accepted; sign-in action order superseded by [0076](0076-clear-sign-in-action-group.md).

Date: 2026-11-13

## Context

The sign-in screen repeated branding, a terminal window header, a slogan and access/privacy explanations around a two-field form. Fixed margins and stacked spacing made the document 1,213 CSS pixels tall in a 390 × 664 usable phone viewport. Sign-in, registration and Google actions required scrolling before any keyboard or validation error appeared.

## Decision

Give signed-out pages a single compact brand header and task heading. Remove the decorative window/footer, slogan and redundant access explanations. Shorten the optional checkbox to “Keep me signed in” and remove the session-duration paragraph. Keep the existing sign-in, sign-up and optional Google action order and all authentication semantics.

Use shared 16px control text and 48px fields/buttons, a checkbox label target of at least 44px, compact rem spacing and safe-area-aware page padding. On phones, place the form at the top without a surrounding window border; on desktop, center a bounded panel. Apply the same shell and concise instructions to email verification, password setup and account-status screens.

Use a minimum small-viewport height and normal document flow. Never hide overflow, fix the document height or shrink controls to force a fit. Ordinary sign-in should fit common usable phone viewports including 375 × 548 with Google enabled. Longer content, errors, a keyboard, landscape orientation and enlarged text may scroll naturally. Verification password setup targets a 390 × 664 usable viewport at default text size.

Session lifetimes, checkbox default, cookies, CSRF, password rules, Google identity checks, email ownership verification, throttling and administrator approval remain unchanged. No credentials, runtime settings, schema changes or external dependencies are introduced.

## Consequences

Authentication actions are available without initial scrolling on the tested phone sizes. Brief instructions explain the current step; detailed session policy remains in account/operations documentation. Browser geometry checks supplement visual inspection, including Chromium and WebKit, text enlargement and reduced-height fallbacks. Linux WebKit checks do not replace a physical iPhone check with Safari browser chrome and its onscreen keyboard.

Evidence: [authentication layout verification](../../reports/auth-layout-verification-2026-11-13.md).
