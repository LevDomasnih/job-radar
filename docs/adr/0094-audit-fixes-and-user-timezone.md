# 0094: Audit fixes, read-only GET invariants and per-user timezone

- Status: Accepted
- Date: 2026-11-21

## Context

A comprehensive audit across the codebase, documentation and tests surfaced several functional bugs, security/isolation gaps, fragile operational assumptions, outdated docs and dead compatibility branches:

1. **Jev request size & validation**: `evaluation.jev()` repeated the ~5.5 KB `state["instructions"]` string inside every question instruction (inflating payloads near OpenRouter's 200 KB cap), retained unverified passage references when `compensation_fit` annual base pay was unestablished, and lacked a manual `not_applicable` override option for neutral requirements (`language_fit`, `education_fit`).
2. **Partial-run email digests under failure-alert suppression**: when the rolling 7-day failure-email cap was active, `email_digests.enqueue()` and `process_one()` dropped or cancelled the entire digest even when a partial run had qualifying new matches.
3. **Tenant scoping & read-only GETs**: `POST /jobs/{job_id}`, `POST /jobs/{job_id}/state` and targeted `POST /runs` did not check `discovery.in_scope()`; Inbox's search dropdown leaked `owner_id IS NULL` CLI segments; `GET /` and `GET /?reset=1` wrote `workspace_state.inbox_query`; `workspace.Inputs` loaded all global `companies` rows instead of only those referenced by the owner's in-scope jobs.
4. **Form & historical draft crashes**: removing a duplicate draft query in Advanced search raised `IndexError` because deduplication ran before `entries.pop(index)`; `search_suggestions.present()` raised `KeyError` on historical drafts using non-search OpenRouter models; manual application URL edits (`update_by_id(..., 'position')`) bypassed `SourcePositionExists`.
5. **Hardcoded timezone & operational fragility**: application calendar dates (`today()`, `calendar_date()`, `/track`) were hardcoded to `Europe/Berlin` instead of an account setting; Telegram commands and guided `/track` rejected benign 1–5s NTP clock skew; `FreehireClient` rejected retryable 5xx responses carrying `Content-Encoding: br` before retrying; `ingestion/pipeline.py` ran the legacy Germany classifier for dashboard collection and wrote `searches`/`ingestion_runs` outside `Repository.transaction()`.
6. **Dead compatibility code & stale docs**: retired web-search/citation diagnostic fields, orphaned `POST /setup`, inert `notify_quiet` / `collection_limit` form bindings, and contradictory docs/tests remained in the repository.

## Decision

1. **Per-user IANA timezone (`Settings.timezone`, default `Europe/Berlin`)**:
   - Store validated IANA timezone names in `Settings.timezone` (excluded from `evaluation_config()` so changing timezone never invalidates AI caches or requires a schema migration).
   - Derive the default automatically during registration (`/register`, `/join/{token}`, and `/auth/google/start` → callback via a short-lived `HttpOnly` `jr_reg_tz` cookie) using progressive browser detection (`Intl.DateTimeFormat().resolvedOptions().timeZone`), falling back to `Europe/Berlin` when missing or invalid and never overwriting an existing account's saved timezone.
   - Allow users to change their timezone on `/account` via CSRF-protected `POST /account/timezone`, and apply it to `applications.today()`, `calendar_date()`, `records()`, manual creation/edits, and Telegram `/track`.
2. **Evaluation, email & scope hardening**:
   - Keep shared `state["instructions"]` once in `payload["state"]["instructions"]` (bump `EVALUATOR_VERSION` to `4.3.0`, `SCREENING_VERSION` to `3.3.0`), clear unverified `compensation_fit` evidence when annual base pay is unestablished (including customized requirement/label kinds), and allow manual `not_applicable` overrides on neutral requirements.
   - When the 7-day failure-email cap is active on a partial run with qualifying matches, strip `failure_code` and still deliver the match digest in both `enqueue()` and `process_one()`.
   - Enforce `discovery.in_scope()` on job/state mutations and targeted runs; restrict the Inbox search-segment dropdown to `owner_id=?`; scope `workspace.Inputs.companies` to the owner's in-scope jobs; enforce `SourcePositionExists` on manual position URL edits (with SQL `instr()` pre-filtering).
   - Keep `GET /` and `GET /?reset=1` strictly read-only; persist Inbox filter context via `POST /navigation/context` and clear it via CSRF-protected `POST /inbox/reset`.
3. **Reliability & cleanup**:
   - Tolerate up to 5 seconds of NTP clock skew (`CLOCK_SKEW = 5`) on Telegram command/link/draft timestamps while preserving strict `activated_at` backlog rejection (and setting `activated_at = min(clock, sent_at)` on link).
   - Check retryable HTTP statuses (`429, 500, 502, 503, 504`) before validating `Content-Encoding` in `FreehireClient`, skip legacy classification during dashboard collection (`classify_jobs=False`), and wrap pipeline metadata writes in `repo.transaction()`.
   - Remove retired citation/search diagnostic fields, orphaned `POST /setup`, dead `notify_quiet` writes, and unused `search_config` worker arguments; fix Advanced search duplicate removal and `search_suggestions.present()` model lookup.
   - Update stale docs, fix broken test fixtures/assertions, add end-to-end `cv_parser` socket/fork/seccomp tests, Jev failure/protocol coverage, and regression tests for every fix.

## Consequences

- Jev payloads shrink substantially with zero loss of prompt policy, avoiding 200 KB overflows on long postings.
- All dashboard `GET` requests are strictly read-only and all vacancy mutations/targeted runs are owner-scoped.
- Users outside `Europe/Berlin` get accurate local application dates automatically on signup and can change their timezone at any time in Account settings without affecting AI cache keys or UTC budget windows.
- Existing databases require no migration because `Settings.timezone` defaults safely in `settings_json`.
