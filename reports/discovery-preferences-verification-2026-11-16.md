# Discovery preferences and separate notes verification

Date: 2026-11-16. Scope: explicit collection preferences, adaptive generated plans, note privacy, source filters and measured query overlap. Focused review by the current subscription-authenticated Codex agent; no separate reviewer or paid review API.

## Contracts checked

- Owner-scoped, CSRF/origin-protected profile/location/search saves merge only their subsection. Add/remove location previews and validation errors preserve drafts without saving or starting work. Another account's settings remain unchanged.
- Search notes reach only query generation; filtering notes reach job screening/text evaluation. Search-only edits preserve both paid-stage keys. Working-language/eligibility changes invalidate affected evaluation semantics. Legacy Germany rules cannot decide structured location preferences.
- Server-owned location rules and source filters compile role groups deterministically. A mocked nine-query task uses one AI call and nine bounded agent-search samples, with no ingestion/digest/implicit Apply. Unknown/hostile fields, invalid plans, duplicates and overflow fail validation.
- Preview measures distinct sampled source IDs, without claiming total-query overlap. Actual collection counts distinct positions once across refresh/backfill pages and distinguishes additional vs earlier-query overlap; durable coverage matches committed data.
- Manual edits and private preset duplicate/apply preserve city, employment and language filters. New empty fields preserve existing source-segment identities/cursors.
- Migration 030 preserves old profile context as filtering notes, leaves search notes empty and retains historical raw snapshots and credential ciphertext. Reopening is idempotent. Legacy suggestion drafts remain readable/editable and stale for direct Apply.
- Full CI exposed unnecessary JSON reformatting for already-current settings. Restrict migration updates to rows requiring conversion; keep the existing exact-byte schema-five preservation assertion and add an already-current indented-JSON regression case.

## Verification

- Affected discovery, workspace, navigation, focused-preference and new preference contracts: **60 passed, 7 expected opt-in browser skips**.
- Final note/location/legacy-draft and profile contracts: **27 passed**. Separate stale-draft revision and preference follow-up: **10 passed**.
- Browser flows: **6 passed**, covering native Chromium at 320px, iPhone/WebKit at 375px and Chromium at 1440px. These exercise location editing, employment/language/search-note saves, generation, four-query previews, manual editing/explicit Apply, copy controls, separate filtering notes, validation drafts, education and secondary navigation. New forms and previews reflow at 100%/200% text. JavaScript errors fail the flows. Saved screenshots inspected in `/tmp/job-radar-search-suggestions-browser/`.
- JavaScript syntax and Git whitespace checks passed. Required PR CI supplies the full offline suite, package build and production/development Compose validation.
- An isolated loopback branch stack runs at `127.0.0.1:8825`; web and worker are healthy. Its persistence directory is separate from production and the established local pilot. Restart checks cover schema 030, accounts/settings, ciphertext/master key, presets/drafts and run/billing history.
- Read current official Freehire OpenAPI and public language facets to confirm country/city, employment-type and posting-language support. No real job collection, paid generation or notification send was used for routine verification.

## Limits

Source tags can be incomplete or wrong; explicit employment/posting-language filters can omit untagged positions. City values must match source vocabulary, and ignored filters fail visibly. Remote/relocation metadata cannot prove legal eligibility. Sample overlap is not market recall. More queries increase possible collection requests under unchanged per-query limits, while evaluation/spending limits remain unchanged. Prompt compliance and live model quality are not established by mocked tests.
