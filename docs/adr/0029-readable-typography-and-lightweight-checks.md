# 0029: Readable typography with lightweight checks

Status: Accepted. Supersedes the small typography scale in [0009](0009-monochrome-console-interface.md).

Date: 2026-11-12

## Context

The console-inspired appearance is welcome, but 13px body text and 9–12px navigation, metadata and helper text are difficult to read. The application contains substantial descriptions, settings and account controls. An automated accessibility score alone does not establish comfortable reading size; Lighthouse removed its font-size audit in version 13, and manual checks do not contribute to its accessibility score.

## Decision

- Preserve the dark palette, local JetBrains Mono, system-sans headings, status accents and existing workflows. Change typography and the space required to display it. Limit long reading blocks to 75ch.
- Define a relative scale in `theme.css`: 1rem body/controls, .875rem supporting metadata, 1.0625rem long descriptions, with a 100% root that honors browser font preferences. These resolve to 16/14/17px at the default root. All meaningful text is at least 14px at that default; these sizes are project design choices, not a WCAG-mandated minimum.
- Remove small-text overrides at responsive breakpoints. Widen the desktop sidebar to 17.5rem, allow card actions to wrap, and use a single-column menu on narrow phones. Keep controls and actions reachable as text grows; do not clip meaningful content to retain density.
- Verify measured text/control sizes and layout with synthetic accounts across the actual screens, phone/tablet/desktop widths, larger root text and narrow-viewport reflow. Keep normal text contrast at least 4.5:1 (large text 3:1), and support text resizing to 200% without losing functionality.
- Use a one-off Lighthouse accessibility comparison on representative authenticated desktop/mobile pages, alongside browser inspection. Record tool version, methods and limits. Do not introduce a Node frontend build, a new required CI audit, or use a numerical Lighthouse score as a readability or full WCAG certificate.

## Consequences

The interface has fewer tightly packed rows and larger readable labels while keeping its visual language. A shared scale makes future adjustments consistent and respects user font settings. Existing responsive browser flows remain the regression checks. Automated results supplement visual/keyboard review and actual user feedback; they do not replace them. Correct the existing home-link accessible name to include its visible `vz` label, supporting voice-control targeting. No authentication, account, provider, storage or ranking behavior changes.

[Recorded comparison](../../reports/readability-verification-2026-11-12.md).

References: [Lighthouse's retired font-size audit](https://developer.chrome.com/docs/lighthouse/seo/font-size), [accessibility scoring](https://developer.chrome.com/docs/lighthouse/accessibility/scoring), [WCAG text resizing](https://www.w3.org/WAI/WCAG22/Understanding/resize-text.html), [WCAG text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html).
