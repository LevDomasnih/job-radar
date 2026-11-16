# Location-only destination preferences verification

Date: 2026-11-16

Scope: [0062](../docs/0062-location-fit-without-relocation-or-visa.md), removing relocation/sponsorship controls and their default review gates after explicit save.

## Validation

- Existing destination, location-arrangement, shared-language and focused-preference checks: 93 passed initially; the one outdated expectation for a rendered sponsorship radio was updated to assert that it is absent, then the affected native action/persistence test passed. Legacy parsing, keys, frozen queues and older form compatibility remain covered.
- Seven new location-only tests passed, covering Germany remote plus London hybrid with no eligibility inputs; deterministic source groups; retired values absent from both paid contexts/keys; unchanged generator/source semantics; legacy snapshots; custom/disabled/default criteria; unknown language review; forged retired fields; invalid city recovery; owner/CSRF/origin checks; native draft-only actions, atomic save and stale old-editor rejection.
- The new tests and private-criteria suite also passed together (14 tests). Missing default location criteria render disabled with the correct Location fit template and enable under the new policy without resurrecting legal-eligibility instructions.
- Final three offline browser flows passed: 320px Chromium without JavaScript, 375px WebKit and 1440px Chromium, including 200% text and unsaved navigation. Add/remove destinations, exclusions, source drafts and multi-language controls continue to work with no relocation/visa UI. Phone screenshots were visually inspected.
- Actual isolated Compose smoke passed: current Germany remote plus London hybrid, no relocation/visa controls, forged retired destination/sponsorship values ignored, invalid city rejected, persisted Location fit/source setup correct and no synthetic-account run or spending. The later two-line section-merge guard ignoring retired global fields was verified by the final unit suite; the same container smoke is repeated against final source before rollout.
- Required PR CI supplies full offline tests, packaging and production/development Compose validation. `git diff --check` passed.

## Focused self-review

Reviewed changed models, native parsing/actions, preference transactions and draft/error paths, exact-template criterion adaptation/catalog, shared Jev/text inputs and canonical keys, source compilation, assets/navigation and historical snapshots. New policy is explicit and owner-scoped. Missing visa/relocation evidence no longer gates default matching; this is model-directed review, not a guarantee of employer process or legal eligibility. Custom/disabled instructions remain private and unchanged. Old raw settings/history/queued work retain their meaning until an explicit current-settings save. No SQL migration, provider retry/call, run, delivery or spending is introduced. Existing country validation, bounded lookup, request limits, parser and secret isolation remain intact.

Production/local before-and-after private digests and exact-image/HTTPS/readiness checks verify the release operationally. They are performed after merge rather than asserted in this pre-merge source report.
