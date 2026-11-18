# Sol medium search-generation verification

Date: 2026-11-18

New generation intents use GPT-6.2 Sol at medium reasoning. The revised prompt includes three synthetic worked examples and explicit term syntax; the strict schema includes title item length/pattern, readable text and category enums. Search-only pricing/model selection is independent of vacancy review. Previously valid Luna drafts and both vacancy cache keys are preserved.

## Live compatibility check

The [new observations](search-sol-medium-validation-2026-11-18.json) retain all twelve paid requests: six synthetic profiles each with Luna without reasoning and Sol medium. The revised production prompt/schema and normal reservation/transport/settlement paths were used. Sol's 6,000-token cap includes reasoning; Luna's comparison cap remains 4,000. Historical low-effort pilot reports are unchanged. The helper now uses the separate search route rather than temporarily adding Sol to the vacancy-review registry.

Sol passed application validation for **6/6** profiles, hit 32/36 fixed positive-title examples and all 12 required role families, with zero hits in the 24 fixed negative examples and no tested identity/filter/grade guard flags. Mean request latency was 3.95 seconds; total reported Sol cost was **$0.023365**, with no unsettled reservations. One title matched two generated groups. These small synthetic checks establish request compatibility and basic coverage only, not production reliability or market recall.

The comparison Luna output passed 5/6 profiles, hit 24/36 positive examples across all attempts (failed plans count as zero), and had zero negative hits among accepted plans. Its first backend plan failed a role-group business validator after HTTP 200/stop; the content-free diagnostic identifies `roles[1]`, without retaining a specific offending value. That failed attempt remains charged and was not retried. Luna total reported cost was $0.000886575. Both models together cost **$0.024251575**, below the $0.40 reservation ceiling, with no outstanding holds. Provider metadata reported zero reasoning tokens; medium effort was requested, but no unreported thinking workload is inferred.

Only the existing development credential was read, and only after explicit live invocation. A new private ignored synthetic-account database was used. There were no Freehire requests, ingestion, account messages or production-setting changes. The final generator hash retains version 5 because the model/prompt update does not change candidate inputs or the accepted query contract; this preserves valid historical drafts and does not change any of the tested request payloads.

## Offline and browser checks

- Initial search setup, generation, pilot and focused preference checks: 50 passed.
- Generation (including three new route/schema/budget regressions), pilot, CV profiles and pre-launch contract checks: 69 passed.
- Final search-generation/checklist browser flows: 5 passed, including native 320px, enhanced WebKit 375px and Chromium 1440px, preview/edit/apply, first-time completion and enlarged text. Phone screenshots include the Sol medium label and retain natural wrapping.
- Schema inventory consistency and whitespace checks passed. Required PR CI supplies the complete offline suite, packaging, Compose validation, browser workflows and isolated timing check.

The [prior checklist/age verification](search-checklist-verification-2026-11-18.md) remains applicable to unchanged behavior. The final focused subscription review covers owner/CSRF/origin boundaries, initialization transactions and additive migration, old/new snapshot decoding, search-stage pricing/reservations, cancellation/failure accounting, source previews, explicit application and deployment compatibility. The exact-head attestation is recorded on the PR after the final commit; this is a focused self-review, not an independent application audit.
