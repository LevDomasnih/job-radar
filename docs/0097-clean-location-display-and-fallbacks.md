# 0097: Clean location sanitization, structured fallbacks and card omission

- Status: Accepted
- Date: 2026-11-21

## Context

Upstream `freehire` occasionally emits `"location": ","` (or dangling commas such as `", Germany"` or `"Berlin, "`) when concatenating empty city/country tokens. Because `","` is a truthy string, it was stored verbatim and rendered literally as `","` on posting cards, detail headers, run results, and digests.

## Decision

1. **Sanitize comma and placeholder location strings (`clean_location`)**:
   - Split raw location strings on commas, trim whitespace and separator punctuation, discard empty or placeholder segments (`""`, `"-"`, `"n/a"`, `"null"`, `"none"`, `"unspecified"`, `"unknown"`, `"tbd"`), deduplicate adjacent identical tokens, and return `None` when no meaningful segment remains.
   - Apply `clean_location()` during ingestion (`ingestion/normalize.py`) for all newly collected or updated jobs.
2. **Fall back to structured geography metadata (`display_location`)**:
   - When `clean_location(job["location"])` is empty, derive a readable label from structured `countries` (via `COUNTRIES`), `regions` (via `REGION_LABELS`), and `work_mode` (via `MODES`), e.g. `Germany · Remote`, `European Union · Hybrid`, or `Remote`.
   - Apply `display_location()` in `platform/inbox.py` *after* computing `evaluation_key`/`screening_key` so existing production AI evaluations remain cache-valid without re-evaluation, as well as in `results.py`, `applications.py`, `search_suggestions.py`, and `email_digests.py`.
3. **Hide unknown locations on cards; show muted fallback only on detail headers**:
   - In `templates/inbox.html`, render `<div class="job-location">` only when `job.location` is truthy after `display_location()`.
   - In `templates/detail.html`, render `{{ job.location or 'Location not specified' }}` in the muted detail header line.

## Consequences

- Posting cards never show `","` or noisy placeholder lines when location is unknown, and automatically display structured country/region/mode fallbacks when available.
- Existing cached AI evaluations in production are preserved without invalidation.
