# Shared language preferences verification

Date: 2026-11-16

Scope: one owner-private multi-language selector for posting collection and CV-aware AI review, Fellowship removal from new choices, and the directly observed location-picker focus/blur race. Design: [0061](../docs/0061-shared-working-and-posting-languages.md).

## Checks

- 60 focused discovery-preference, suggestion, workspace-completion and section-merge tests passed.
- 75 shared-language, location-arrangement and destination tests passed. New checks cover distinct/bounded catalog choices, old semantic/generator keys, canonicalization, CV-aware language instructions, source OR parameters, empty selection, owner isolation, CSRF, atomic invalid saves, frozen queued runs, stale editor rejection, manual query compatibility and Fellowship rejection.
- Three offline browser flows passed: native/no-JavaScript Chromium at 320px, enhanced WebKit at 375px and Chromium at 1440px, including 200% text. Covered multiple checked languages, search/no results, keyboard Enter/Escape/Space, save, mock generation/preview, draft editing/application and unchanged private delivery/usage behavior. Inspected phone screenshots; the picker uses the existing theme/control size without nested fieldset borders or horizontal overflow.
- Two initial enhanced browser failures occurred before the language flow, in existing location controls. A stale blur closed a newly focused list; hiding inline guidance on blur could move the next control mid-click. The focused correction retains guidance, ignores stale focus closures and prevents combobox Enter from submitting the whole form. Both enhanced flows and the complete final three-flow check passed after the fix.
- Actual isolated Compose stack passed HTTP sign-in, language Save, invalid-language rollback, retained legacy role-query capture, authoritative search-page rendering and persisted readback. Every effective query contains the combined posting-language filter and review receives readable language names. No run, AI usage or delivery was created for the synthetic account.
- Development web, worker and networkless CV parser report healthy. Source/provider tests use mocks; no real API generation, source fetch or notification was used.
- `git diff --check` passed. Required PR CI supplies full offline tests, packaging and production/development Compose validation before merge.

## Focused self-review

Reviewed changed models, canonical source parameters, suggestion compilation/preview/hashes, preference/query POST paths, worker snapshot consumption, shared screening/final context and keys, browser navigation/unsaved tracking and themed native controls. Existing tenant, origin/CSRF, transactional section merges and readonly deployment boundaries remain in place. New values are bounded server-side; JavaScript uses text content and no browser persistence/network calls. Legacy literals remain parseable without exposing new Fellowship choices. No SQL or stored-account migration is introduced.

Legacy settings and both paid keys remain unchanged without explicit language adoption. Adopted languages override per-query/preset source filters, including empty selections, and obsolete prose does not change the new semantics. Language uncertainty is model-directed human review through enabled criteria; it is not a deterministic claim to understand every language requirement. Source language tags can omit relevant postings. Existing admin, login, secrets, CV encryption/parser and notification policies are unchanged.

Release verification additionally checks exact reviewed images, production HTTPS/private backend health, healthy local pilot and unchanged schema/accounts/raw settings/encrypted secrets/key/history through private before/after digests. Those operational results are recorded with the deployment rather than asserted by this pre-merge report.
