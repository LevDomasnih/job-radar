# Typography and accessibility check — 2026-11-12

Body text is now 16px, controls 16px, supporting metadata at least 14px and long descriptions 17px at the browser's default root. Shared rem units honor browser font preferences; the monochrome palette, console font and account workflows remain intact. The desktop sidebar and narrow-phone menu accommodate larger labels; card actions wrap and long reading blocks are limited to 75 characters per line.

| Observation | Before | After |
| --- | --- | --- |
| Body text | 13px | 16px |
| Smallest sampled meaningful text | 9px | 14px |
| Body after root text doubled | 13px, fixed px ignores root preference | 32px |
| Layouts checked per phase | 129 | 129 |
| Page overflows | 0 | 0 |
| Controls below 44px | 0 | 0 |
| Sampled text-contrast failures | 0 | 0 |
| Lighthouse accessibility, all four representative pages | 100/100 | 100/100 |
| Lighthouse diagnostic | Visible `vz` absent from the home link's accessible name | Corrected; no failed rules reported |

Lighthouse did **not** identify the tiny text as a readability problem. Its [font-size audit was removed in version 13](https://developer.chrome.com/docs/lighthouse/seo/font-size), and [not all diagnostics affect its score](https://developer.chrome.com/docs/lighthouse/accessibility/scoring). The font scale is therefore a separate project target. WCAG does not prescribe these exact font sizes; relevant checks include [text enlargement](https://www.w3.org/WAI/WCAG22/Understanding/resize-text.html) and [text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html).

The comparison used Lighthouse 13.6.0, temporary local Chromium and synthetic accounts. Eighteen screens were inspected at 320, 390, 768, 1024, 1440 and 2048 CSS pixels, with an additional 200% root-text pass and expanded mobile menus. These checks found no text below 14px, visible form/button text below 16px, control target below 44px, page overflow or sampled contrast failure after the change. Five existing browser flows passed, including sign-in/signup, admin approval, Google, dashboard content and private account controls.

This is a focused readability check, not a full WCAG audit. Root-text enlargement and narrow reflow were tested separately; real browser zoom, keyboard interaction and the user's reading comfort remain relevant. No production accounts, secrets, session tokens, private jobs or external provider calls were used. Raw Lighthouse headers/reports remain private temporary files; only credential-free summary results are committed.

[Machine-readable measurements and methods](readability-verification-2026-11-12.json). Compare default rendered sizes and enlarged layouts in browser DevTools; use Lighthouse's accessibility category on a signed-in synthetic development page for future spot checks. Existing opt-in browser checks remain `RUN_BROWSER=1 uv run pytest -q tests/test_browser.py::test_dashboard_responsive_surfaces tests/test_browser_oauth.py`; no Lighthouse CI requirement or frontend build was added.
