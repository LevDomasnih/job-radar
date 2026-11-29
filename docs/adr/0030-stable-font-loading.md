# 0030: Stable font loading across navigation

Status: Accepted. Supersedes the font-loading policy of [0009](0009-monochrome-console-interface.md); preserves the readability scale of [0029](0029-readable-typography-and-lightweight-checks.md).

Date: 2026-11-12

## Context

Every response received `Cache-Control: no-store`, including public font binaries. Server-rendered navigation fetched both weights again; CSS discovered them after the stylesheets loaded and `font-display: swap` showed system monospace before JetBrains Mono. This produced a visible font change on every click. Previous browser measurements waited for font readiness and missed the transient rendering.

## Decision

- Keep the existing fonts, readable sizes and server-rendered navigation. Preload both local WOFF2 weights in the shared head, matching the CSS URLs and anonymous CORS mode.
- Name font binaries with the first twelve hexadecimal characters of their SHA-256 content digest. Allow public, one-year immutable caching only for successful GET/HEAD responses for those explicitly listed paths, without cookies. Preserve `no-store` for all other responses. New font bytes require new filenames and matching preload/CSS/allowlist updates.
- Use `font-display: optional`. Slow or failed first-visit downloads leave readable system monospace for that document rather than replacing already visible text. Subsequent pages use the cached custom font when available. Do not hide the page or require JavaScript for text rendering.
- Test actual rendered regular/semibold glyphs before delayed downloads finish and after they finish. Exercise genuine link navigation with normal, 600ms delayed and unavailable fonts. Browser request interception is unsuitable for the cache check because it disables the browser cache. Also verify cache headers, conditional/range responses, filename digests and private-page cache isolation.

## Consequences

Warm navigation reuses the same fonts without requesting their binaries from the server. The first visit on a slow connection may use fallback typography for that page, while keeping text readable. Private content remains uncached. No account, ranking, storage, provider, SMTP or Google identity behavior changes. Browser evidence is Chromium-specific; the CSS policy is standard and does not claim a test on every browser.

[Verification](../../reports/font-loading-verification-2026-11-12.md). References: [font display specification](https://www.w3.org/TR/css-fonts-4/#font-display-desc), [preloading optional fonts](https://web.dev/articles/preload-optional-fonts).
