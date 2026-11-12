# Font loading verification

Date: 2026-11-12. Local browser evidence uses synthetic accounts and temporary SQLite databases, without external provider calls.

## Reproduction

Base: `97f02e9085de7cd535cb551c43d9400120f19b4b`.

Production font responses were `Cache-Control: no-store`. In isolated Chromium, an ASGI middleware delayed font responses by 600ms without disabling the browser cache. Actual link navigation through inbox, criteria and preferences fetched both font weights on each page (six requests). Chrome DevTools `CSS.getPlatformFontsForNode` showed Liberation Mono at 160ms after DOM readiness and JetBrains Mono after a further 700ms on all three pages. Both regular and semibold text changed.

## Changed behavior

The same probe with the fix made two font requests on the first page and zero on the next two pages. The slow first page kept its readable fallback; subsequent pages used the cached JetBrains weights at both observations. None of the three documents changed rendered fonts between observations.

`tests/test_font_loading.py` checks the same behavior across six pages (inbox, criteria, preferences, connections, account and runs) with normal, delayed and unavailable font responses. It deliberately inspects glyphs before font readiness. All three browser scenarios and the cache/privacy test passed: **4 passed**. Normal and warm delayed-font navigation use both custom weights; failed fonts leave readable fallback text. The tests do not intercept browser requests, since interception disables caching.

The HTTP test verifies matching preload/CSS URLs, filename content hashes, anonymous CORS preloads, correct WOFF2 media type, public immutable font caching, no session cookies on cached responses, HEAD, conditional 304 and range 206. Private HTML/account/export responses, ordinary static files, rejected methods and missing files remain `no-store`.

Additional focused verification: **12 passed** covering session lifetime/rotation/revocation, secure cookies, escaped dashboard rendering and responsive surfaces at 375, 768 and 1440px. An isolated Compose stack on loopback port 8822 built successfully with `.env.example`, bootstrap disabled and separate empty data; both web and worker are healthy. The packaged font response has the expected cache headers and `/healthz` returns `{"status":"ok"}`.

## Scope and limits

The binary fonts and typography sizes are unchanged. The slow first document may retain system monospace for its entire lifetime; a subsequent navigation can use the downloaded font. Checks use Chromium and sample rendered glyphs at two points, rather than claiming an exhaustive frame trace or cross-browser accessibility audit. Existing responsive and session checks supplement these targeted tests. The required PR workflow runs the complete offline suite and packaging/Compose checks. No Lighthouse gate, frontend build or additional AI reviewer process was added.
