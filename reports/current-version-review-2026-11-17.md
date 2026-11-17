# Current version review — 17 November 2026

Reviewed head: `8419c9224d3868ff07453f6711e81dffc9ab99d4` on `codex/prelaunch-refactoring`.

Remediation: all five findings are addressed in the follow-up implementation. See [the remediation record](current-review-remediation-2026-11-17.md) and [0069](../docs/0069-current-results-and-recoverable-briefs.md). Findings and reproduction results below describe the reviewed head before those fixes.

Scope: follow-up review of remediation/refactoring commits `68512bd` through `8419c92`, against the current contract in ADR 0068. This is a focused self-review with new failure probes, not an independent audit. Application code was not changed during this review.

## Assessment

The changes improve code and data-model quality. One settings/snapshot contract, one destination representation and removal of retired research entities eliminate real branching and ambiguity. The clean pre-launch baseline preserves the important ownership, ledger and delivery boundaries. Explicit transaction ownership, settings revisions, separate workflow modules and small browser modules make the application easier to maintain without adding infrastructure.

The previous implementation report's statement that no unresolved findings remained was too strong. Five additional defects are reproducible at the current head. Most concern behavior retained during extraction; they do not justify reverting the refactor. All are P2: material correctness or reliability issues, with no urgent P1 demonstrated in this review.

## Findings

### 1. P2 — Run decisions still ignore manual requirement corrections

Source: [run_execution.py](../src/job_radar/platform/run_execution.py), lines 116–130; compare [results.py](../src/job_radar/platform/results.py), lines 21–30.

`score()` now respects requirement overrides, and result storage reads them, but execution calls `score(result, settings)` without overrides and derives `confirmed_failure` directly from the uncorrected findings. The same uncorrected score supplies the run's excluded count.

Reproduction: save a manual `location: met` correction before an evaluation. Have Jev return an evidenced `location: unmet` at confidence 0.99, with summaries enabled. Only the screening request is made; the text brief is skipped, and the result is stored as complete. The user's displayed ranking and execution policy therefore disagree. Subsequent normal processing sees the completed cache instead of recovering the missing brief.

Change: read live owner corrections for the execution decision and use the same effective requirement policy for brief selection, ranking and counters. Cover `met`, `unknown` and `unmet` overrides, including corrections to an assessment whose brief was previously skipped. Preserve explicit paid-action and semantic-cache rules.

### 2. P2 — A valid current evaluation is hidden when settings are reverted

Source: [inbox.py](../src/job_radar/platform/inbox.py), lines 32–35 and 59–67.

The query selects the latest evaluation for each owner/job across every semantic key. It then treats that row as stale when its key differs from the current settings, without looking for another stored row matching the current key.

Reproduction: store complete evaluation A, change additional skills and store evaluation B, then restore settings A. The original complete A evaluation remains available, but the Inbox shows a stale/pending rules baseline. It disappears from current-result selections until another run refreshes its timestamp. Queue planning already locates the matching key, so queue and Inbox disagree.

Change: select by owner/job/current semantic key, retaining the latest unrelated result only as historical metadata. The request-local `Inputs.results` map already contains the keyed evaluations. Prepared-read fingerprints must include the result actually selected.

### 3. P2 — The dashboard loses explicit hybrid labels outside the CLI geography

Source: [evaluation.py](../src/job_radar/platform/evaluation.py), lines 94–99 and 112–117; [classifier.py](../src/job_radar/filtering/classifier.py), lines 174–177.

The dashboard maps the CLI's `opportunity` pool back into a work-mode label. That pool emits `germany_hybrid` only when CLI geography is eligible. It emits `unknown` for an otherwise explicit hybrid role outside that geography.

Reproduction: a London posting has `work_mode=hybrid` and explicitly requires two days in the London office per week. With the default residence country DE, `rule_assessment()` returns no hybrid label and says the working arrangement needs confirmation. Attendance evidence and destination fit are different facts; the current dashboard supports destinations independently of residence.

Change: use generic effective attendance evidence independently of CLI eligibility/pool selection. Keep the Germany engineering CLI's behavior intact. This also gives a concrete reason to remove the remaining dashboard dependency on CLI pool policy rather than carrying its irrelevant evidence and cache-version coupling forward.

### 4. P2 — Jev confidence bounds are checked after invalid values can be hidden

Source: [evaluation.py](../src/job_radar/platform/evaluation.py), lines 381–406.

The new boolean guard is an improvement, but validates only raw numeric types. Jev combines an answer confidence and evidence confidence with `min()` before constructing the bounded Pydantic finding. An out-of-range input can disappear in that reduction.

Reproduction: return a rating answer with confidence `2` and supporting-passage confidence `0.99`. The adapter accepts a confidence-0.99 finding instead of rejecting the malformed answer. The same construction is used for requirements, benefits and product cautions; confidence can affect brief suppression and exclusion.

Change: validate each supplied raw confidence against 0–1 before combining it, and validate the score scale before conversion. A small typed Jev answer boundary or explicit field checks suffice. Retain genuine numeric zero and boolean rejection.

### 5. P2 — Concurrent first startup can read a partially created master key

Source: [security.py](../src/job_radar/platform/security.py), lines 42–56.

`O_EXCL` elects one creator, but the final key pathname becomes visible before its bytes are written and flushed. Another web/worker constructor treats that pathname as an existing usable key and reads it immediately.

Reproduction: pause the creator immediately after file creation, before its first write, then construct a second Vault for the same path. The reader raises `ValueError` on the empty key. A creator crash in that interval leaves an invalid final key file that later starts cannot use.

Change: publish a fully written, synced private key atomically without replacing an existing key, or serialize creation/read with a process-safe lock. Keep invalid-existing-key refusal; never regenerate a key over retained ciphertext. Add concurrent publication and interrupted-creation tests alongside the existing missing-key guards.

## Further cleanup and quality evidence

Keep Python/SQLite, one worker, server rendering and plain JavaScript. The remaining fixes need small shared policy functions and explicit provider validation, not a generic pipeline, dependency container, ORM replacement or frontend framework. Dense statements in extracted workflows can be expanded when those functions are changed.

The removed compatibility tests mostly correspond to intentionally retired contracts. Defensive tests rejecting unsupported credentials and snapshots still serve a live security contract and should remain. Some stale test names/docstrings/imports remain, such as the migration naming and unused imports in `test_provider_migration.py`; clean those incrementally. This review does not establish that every unused symbol or redundant test has been eliminated.

Data-model clarity and validation improved. Real AI assessment quality has not been established by the mocked tests. Before claiming better answers, evaluate a fixed, labeled set of CV/posting pairs covering different destinations and roles, explicit/ambiguous salary, missing requirements, contradictory evidence and misleading source tags. Judge citation support, correct unknowns, false exclusions and rating consistency separately from transport/schema success.

## Verification

- Fresh affected regression run: **173 passed** in 65.76 seconds. Files: `test_prelaunch_contract`, `test_review_remediation`, `test_evaluation_evidence`, `test_openrouter`, `test_known_evidence_ranking`, `test_destination_locations`, `test_storage`, `test_failure_isolation`, `test_telegram_transport`.
- Five new temporary probes outside the repository test suite: **five expected-behavior assertions fail**, independently confirming the five findings. Final probe run: 2.35 seconds. Reproduction details appear above.
- Local evidence: `/tmp/test_job_radar_current_review.py`, `/tmp/job-radar-current-review-probes.txt`, `/tmp/job-radar-current-review-regressions.txt`.
- Earlier backend/browser, package and disposable Compose evidence is retained in the [implementation report](prelaunch-refactoring-2026-11-17.md); those checks were not rerun or counted as fresh results here. Frontend source boundaries were inspected; no additional browser defect was established.
- No paid provider generations, external messages, production-data changes or deployments were performed.
