# 0106: Three-way AI triage, AI mismatch Inbox tab, contextual explanations, location metadata fit and dormant product interest

- **Status**: Accepted
- **Date**: 2026-11-22

## Context

In production runs, users observed too many vacancies landing in **Needs human review**—including strong `7.5+` positions as well as clear requirement failures—while having no dedicated Inbox view for mismatches or brief inline explanations of why an undecided vacancy landed in review or mismatch:

1. `Settings.auto_reject` previously defaulted to `False`, so confirmed requirement failures (e.g. mandatory on-site office conflicts or non-engineering roles) silently landed in **Needs human review** instead of a dedicated mismatch category, even when confidence exceeded `reject_threshold`.
2. When `status == "excluded"` was enabled, `score()` nulled out `ranking["match"]` and no Inbox tab exposed mismatches cleanly.
3. `evaluation.validated()` forced `location` findings citing only `p0` to `"unknown"`, even when structured discovery metadata (`location`/`countries`) clearly matched a selected destination and the posting body did not repeat the listing header.
4. Users who configured `Product anti-interests` while leaving `Product interests` blank saw a dormant `Product interest / Unknown` accordion on Job Detail saying `"Add your product interests in Preferences to enable this rating."`, even though `score()` already skipped the unconfigured rating.

## Decision

1. **Three-way AI triage (`AI match` / `Needs human review` / `AI mismatch`)**:
   - Confirmed requirement failures (`confirmed_requirement_failure()`, i.e. an active requirement marked `unmet` at or above `reject_threshold`, default `0.85`, or manually overridden to `unmet`) now always classify directly as `status = "excluded"` (**`AI mismatch`**, coral `.tone-negative`), regardless of legacy saved `auto_reject: false` flags.
   - Numeric `ranking["match"]` is preserved on `AI mismatch` results and rendered in muted neutral tone (`score tone-neutral`), never sage green. `excluded` vacancies remain excluded from Telegram and email digests.
   - Product anti-interest overlaps (`product_caution`), low-confidence unmet requirements (`< reject_threshold`), unknown requirements, and unrated jobs remain in **Needs human review** (peach `.tone-review`).
   - Add **`AI mismatch`** (`/?view=excluded`) as a dedicated Inbox tab (undecided by default with opt-in `decision=all`, matching `match` and `review`), rename `RESULT_LABELS['excluded']` to `'AI mismatch'`, and keep Overview unchanged without an AI mismatch row.
   - Replace the legacy `Automatic exclusion` checkbox in Connections → AI & spending → Advanced settings with a visible **AI mismatch threshold** (`reject_threshold`) control, while retaining `auto_reject` on `Settings` for backwards-compatible JSON deserialization.
2. **Contextual triage explanations (undecided positions only)**:
   - Add `triage_reasons(job, settings)` in `web/opportunities.py` returning concise criterion-level explanations for `AI mismatch` and `Needs human review` positions.
   - Render `.triage-note` on Inbox cards and a `.notice-error` / `.notice-warning` callout on Job Detail **only when `job.state == 'new'`** (and not tracked/pending). Once marked `Want to apply`, `Applied`, `Ignored`, or in Tracking, the explanation is hidden.
3. **Structured `p0` metadata for positive `Location fit` (`EVALUATOR_VERSION` `4.5.0`)**:
   - Allow `location = "met"` citing `["p0"]` when discovery metadata has non-empty `location` or `countries` and the posting body does not contradict it.
   - Keep `location = "unmet"` citing only `["p0"]` (and `location = "met"` when `p0` has no location/countries) forced to `"unknown"` so dirty source tags can never falsely reject a vacancy.
   - Bumping `EVALUATOR_VERSION` to `"4.5.0"` is transparent under ADR 0101 and does not invalidate existing cached evaluations.
4. **Hide dormant `Product interest` row & clarify Preferences copy**:
   - Omit the dormant `Product interest` row from `Ratings & supporting evidence` on `detail.html` when `settings.product_interests.strip()` is empty and `'product_interest'` is not manually overridden.
   - Add helper text under `Product interests` in `preferences.html`: `"Optional. Used to score Product interest (0–10); leave blank to skip this rating."`

## Consequences

- Existing evaluated vacancies immediately re-classify cleanly into `AI match`, `Needs human review`, or `AI mismatch` without re-evaluation or schema migrations.
- Users immediately see why undecided positions need human review or failed requirements, without cluttering cards or detail pages once they decide to apply, track, or ignore a position.
- Fewer valid remote/local postings fall into `Needs human review` solely because location appears in structured listing metadata rather than repeated in the body text.
