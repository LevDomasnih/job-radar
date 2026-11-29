# 0101: Transparent evaluator updates, preserved stale results and explicit re-evaluation

Status: Accepted.

Date: 2026-11-22

## Context

Previously, any change to `evaluation_key` — whether from a system prompt/version bump (`EVALUATOR_VERSION` / `RULES_VERSION`), a user settings change (`settings.evaluation_config()`), or an upstream posting edit (`content_hash`) — caused `inbox.py` to discard the live AI assessment (falling back to the deterministic `rule_assessment` baseline), evict the position from **Selected for you by AI** and **Needs human review** into **Processed** with a `Needs refresh` badge, and automatically re-queue undecided positions for paid AI re-evaluation on the next routine run. Preliminary Jev-only `screened` rows were also mislabeled as `Needs refresh`.

This created three problems:
1. Deploying evaluator/prompt improvements invalidated every user's existing assessments and triggered unexpected paid re-runs.
2. Tweaking a profile or criterion erased useful summaries/scores from the Inbox AI tabs and made `Processed` display `Needs refresh`.
3. Users could not distinguish between settings changes and upstream posting updates, nor choose whether to spend credits re-evaluating already-assessed positions.

## Decision

- **Resolve the latest completed evaluation transparently across evaluator-version bumps** (`workspace.resolve_evaluation`, `inbox.py`, `queue.py`):
  - Look up the owner's newest completed evaluation (`stage` in `{"complete", "brief_skipped"}`, ignoring Jev-only `stage == "screened"` rows).
  - Prefer an exact `evaluation_key` match; otherwise, if a completed row matches both the current `settings.evaluation_config()` fingerprint and `job["content_hash"]`, treat it as current (`old_settings=False`, `posting_updated=False`, `stale=False`). System `EVALUATOR_VERSION` / `RULES_VERSION` changes remain completely transparent to users and are used automatically for new evaluations and explicit refreshes.
  - Otherwise, classify staleness from stored `config_json` and `input_hash`: `old_settings` (`config_json` fingerprint differs) and `posting_updated` (`input_hash != job["content_hash"]`), with `stale = old_settings or posting_updated`.
  - Keep `pending = True` only when no completed evaluation exists (preserving any current Jev `screened` payload while marking `stale=False`) or when a `brief_skipped` evaluation became recoverable via manual override (`not assessment_complete(...)`).
- **Preserve previous values in Inbox AI tabs and distinguish stale causes in UI**:
  - `processing_result(job)` returns `None` only when `job["pending"]` is true, so stale jobs remain in **Selected for you by AI** / **Needs human review** with their previous summary, findings, and score (score color remains subdued when stale).
  - Inbox cards show **`Evaluated with old settings`** (when `old_settings`) or **`Posting has updates`** (when `posting_updated`) in `.job-tags` (hidden when `review_stopped`).
  - Job detail pages show a warning notice explaining what changed and an explicit single-job button: **`Evaluate with current settings ↻`** (for `old_settings`) or **`Re-evaluate new version ↻`** (for `posting_updated`).
- **No automatic re-evaluation; explicit batch refresh scopes on `/runs`**:
  - Routine `pipeline`, `evaluate`, and scheduled runs (`refresh_scope=None`) never automatically re-evaluate positions that already have a completed evaluation. `execute_run` only calls `save_evaluation` on cached items when `item.cached` is true so prior assessments are never stamped under a new key.
  - Add forward-only migration `007_run_refresh_scope.sql` adding nullable `refresh_scope TEXT CHECK(refresh_scope IS NULL OR refresh_scope IN ('old_settings', 'posting_updated'))` to `app_runs`.
  - On **Runs & delivery (`/runs`)**, show offline estimates and explicit buttons **`Re-evaluate jobs with old settings`** (`refresh_scope=old_settings`) and **`Re-evaluate new version`** (`refresh_scope=posting_updated`) when undecided jobs qualify. Both respect budgets, retry barriers, age/closure limits, and the personal-decisions stop rule.
  - Preferences and Criteria `?saved=1` notices and Inbox **Pool summary** include concise links to `/runs` when undecided jobs have old settings or posting updates.
- **Notifications**: automated email and Telegram digests continue excluding `pending` and `stale` positions, so digests only notify on evaluations matching current settings and current posting content while remaining unaffected by evaluator-version bumps.

## Consequences

- Evaluator releases never wipe user inboxes or trigger silent credit spend.
- Users keep full visibility into prior AI assessments after editing settings or seeing posting edits, while retaining explicit control over when to spend credits re-evaluating single positions or batches.
- Prepared reads (`Inputs.signature`) hash actual evaluation `result_json` payloads so in-place assessment updates invalidate cached views immediately.
