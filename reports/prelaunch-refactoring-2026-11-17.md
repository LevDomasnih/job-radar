# Pre-launch refactoring verification

Date: 2026-11-17

Status: Complete.

Follow-up: the [current-version review](current-version-review-2026-11-17.md) found five additional correctness/reliability issues at `8419c92`. Implementation completion and the passing checks below do not mean the current version has no unresolved findings.

Implementation commits: `2ab6328` (browser boundaries), `00ead93` (current contract/schema), `c7b38a6` (workflow modules), `ffc1ea8` (strict provider numeric boundaries). The final documentation/formatting delta is reviewed separately and changes no executable behavior.

Scope: the authorized [refactoring plan](../docs/refactoring-plan.md), building on review-remediation commit `68512bd`. This is an implementation review and regression verification, not an independent audit.

The dashboard now has one CV-backed settings/snapshot contract, current destination alternatives, shared languages and known-evidence ranking. Retired company research/evidence/products/marks/aliases/associations and ordinary invitations are removed. Plain company notes never enter AI inputs. The Germany engineering CLI remains independent.

The clean baseline replaces 32 migrations and reduces the schema from 62 tables to 52. Pre-baseline databases fail explicitly without erasure. Settings have optimistic revisions; nested write helpers join their caller's transaction. Web workflows and inbox/results/run/notification code have separate modules. Browser helpers share owner/UI validation and deadlines, preserve native forms and protect drafts entered before modules finish loading.

Verification completed:

- Full offline run: **897 passed, 87 skipped**. The two later browser regression cases increase the current default skip count; they passed in Chromium and WebKit. Follow-up checks passed for revision mutations/delivery (**70**) and source/location cleanup (**40**).
- Final provider-boundary follow-up: **207 passed**, including **16 new cases** across text/Jev ratings/confidence. Boolean values are rejected before numeric conversion; genuine zero scores remain valid.
- Functional browsers: **87 distinct cases passed**, including native forms, 200% text, CV replacement, switches, account/deployment mismatch rejection, stalled refresh recovery and delayed-module draft protection. The final broad sweep passed 86; its remaining mobile navigation fixture was corrected and all three cases of that workflow passed on rerun.
- Controlled browser benchmark: **1 passed**, using 232 owner-visible positions and 45 ms injected request latency, run separately from functional/offline suites.
- Intermediate contract/schema tree: **51 checks passed**; the actual staged tree passed **13 contract/render checks** and its generated inventory check before commit.
- Package build, JavaScript syntax, generated inventory and production/development Compose configuration passed.
- Disposable Compose build/startup: web, worker and networkless CV parser healthy; HTTP health passed; 52 tables, one baseline migration, zero accounts, integrity `ok`, no foreign-key violations and a durable worker heartbeat. A synthetic DOCX completed the real isolated parser round trip. Rebuilding/reopening retained the schema and key. The final container source tree matches the workspace byte for byte, including the strict provider boundary.

The Docker host's default network pools were exhausted. Verification used an inspected, unused explicit subnet in a temporary override for its own project; no other network/stack was removed. Verification services are stopped after inspection. All databases used for tests were temporary/disposable. No production database, key, account or deployment was reset; no real provider generation or message was sent.

The [entity inventory](../docs/schema-inventory.md) records ownership, consumers, retention and erasure. [0068](../docs/0068-prelaunch-current-contract-and-schema.md) records the breaking pre-launch baseline and explicit branch reset procedure. Historical migration SQL remains in Git.

Evidence logs retained locally under `/tmp/job-radar-`: `refactor-tests-final.txt`, `refactor-delta-3.txt`, `refactor-source-delta.txt`, `refactor-browsers-final.txt`, `refactor-browser-delta-final.txt`, `refactor-benchmark.txt`, `refactor-type-boundary-final.txt`, `contract-index-tests.txt`, `refactor-build-final.txt`, and the `refactor-compose-*` logs. Counts above describe distinct supported cases; overlapping follow-ups are not added to the full-suite count.

Focused final review covered snapshot rejection and paid keys; tenant visibility and plain-note isolation; CV/key retention and purge; transaction/revision ownership; durable retry/cost/channel behavior; baseline initialization/refusal and reset scope; route dependencies; native/enhanced browser behavior; and packaging/Compose boundaries. The subsequent current-version review identifies remaining defects missed by this verification. Release still requires an explicit operator choice about any pre-baseline development dataset; no automatic upgrade/import is supplied.

Machine-readable evidence: [verification JSON](prelaunch-refactoring-2026-11-17.json).
