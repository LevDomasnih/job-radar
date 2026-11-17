# Known-evidence ranking verification — 2026-11-17

The focused change removes the current evidence-coverage scoring gate, adjusts stock weights/anchors and separates language review from location. It is not a model-quality calibration or an independent audit.

- Focused scoring, migration, stage-contract, private preference, product/equity and dashboard checks: 113 cases, with two fixture/copy assertions corrected and retested. Additional edge checks cover the 30-criterion limit, missing defaults and evaluator-truncated postings.
- Directly affected existing criterion, CV, retirement and destination checks: 84 cases; two assertions updated to reconstruct historical defaults and expect the separate modern language check. The original fixed pre-CV final/screening cache hashes remain unchanged for the old snapshot.
- Browser checks: 10 passed, including 375/1440px, 200% text, native criterion forms, Chromium/WebKit in-place switches, drafts/focus and uncertain-response handling. Inspected the phone weights screenshot: no minimum-coverage input, 4/1/2 fields, known-only explanation and shared controls.
- Branch Compose: web, worker and isolated parser healthy on loopback port 8835. Synthetic-account smoke verified schema 032, default checks, a private weight save, ignored stale coverage input and no run or AI usage.
- Migration tests compare every unrelated table, timestamps, encrypted credentials/key, queued/completed settings and run results; rerunning Store is idempotent. Preserve custom rubrics/weights, disabled states and colliding IDs. New optional-check contracts are tested through both mocked Jev and text responses without live requests.
- Initial broad CI: 1,008 passed and 82 skipped; four old storage/upgrade assertions needed the new migration filename/count and semantic comparison of deliberately compacted current-settings JSON. The focused storage/upgrade cases were corrected and retested; no application-code fix was needed.
- Required PR CI supplies the full offline suite, packaging and production/development Compose validation. Deployment checks additionally compare current account settings against the exact migration output and preserve accounts, credentials, histories, CVs, notes, schedules, spending and deliveries.

No live AI/source calls, synthetic production accounts or outgoing notifications were used for verification. Changed rubrics make current assessments stale under the existing cache policy; reevaluation remains explicit or part of a later configured run.
