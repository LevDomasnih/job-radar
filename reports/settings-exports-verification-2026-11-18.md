# Settings exports and top-bar removal verification

Date: 2026-11-18. Scope: local working-tree changes on `codex/how-it-works-readiness`, following the reusable guide/checklist work. Focused self-review; no independent/full audit or production deployment.

## Review

Removed authenticated top-bar markup, styles and breadcrumb replacement code. Kept the authentication header, meaningful document titles, sidebar selection, skip navigation and mobile session controls. Settings has its own Export destination; Account's deletion disclosure links to it rather than offering downloads there.

Reviewed the separate export module/routes and their dependencies: all downloads authenticate current sessions, use owner predicates and explicit column projections, and take a single read snapshot. Jobs preserve current evaluation/ranking behavior and complete application events, adding posting metadata/text; notes include standalone company notes and all nonempty owner position notes; executions include complete task history with reported charges separate from unresolved reservations. Neither frozen settings/CV snapshots nor saved credentials/delivery payloads are selected. Existing `/export` fields and filename remain supported. Download paths stay outside validated HTML destinations and private prefetch; native attachment links keep the current page intact. No mutations, paid calls, messages, migrations or semantic-key changes.

## Verification

- New export tests: authenticated/revoked access, HTML navigation context versus attachment paths, empty downloads, cross-owner isolation and ignored owner query parameters, standalone notes, 65-run completeness beyond UI pagination, progress/errors, known charges versus held reservations, fixed JSON filenames, no-store headers, secret/snapshot exclusion and no writes.
- Focused offline checks: `tests/test_exports.py`, `test_dashboard.py`, `test_font_loading.py`, `test_everyday_workflows.py`, `test_workspace_completion.py` — **80 passed, 3 opt-in browser cases skipped**.
- Legacy export/notes, full application-history export, compensation flags, workspace navigation and setup checks — **20 passed, 14 opt-in browser cases skipped**. Reused for unchanged legacy behavior.
- Browser checks: export downloads/navigation (3), grouped navigation (6), reusable guide/checklist (3) — **12 passed**. Chromium and WebKit at 320/375/1440 pixels, native no-JavaScript fallback, selected Settings menu, browser back, document titles, in-place navigation, actual downloaded JSON/filenames, unchanged current page on download, 200% text and no horizontal page overflow. Download tests accept only local synthetic traffic.
- Inspected `/tmp/job-radar-exports/export-1440.png`; corresponding narrow captures are in that directory.
- Generated schema inventory, inventory check, documentation links and `git diff --check` pass. Final CSS-only delta moves transient navigation status to 20px after header removal; prior functional/browser evidence is reused.

No real account credentials/CVs, provider/source calls, messages or production data were used. Full offline CI and deployment were not run.
