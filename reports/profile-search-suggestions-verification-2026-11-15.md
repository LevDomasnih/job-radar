# Profile-based search suggestions verification

Date: 2026-11-15. Base: `e01ce5a9ffb8ebd7b10d59df6ea3e39b99770014`.

## Scope and evidence

- Offline contract tests cover one paid request, frozen Luna selection without changing the user's evaluation model, ledger accounting, retained ambiguous charges, invalid output, missing/zero/ignored sources, cancellation/access revocation, stale drafts, owner isolation, CSRF/origin checks, duplicate generation/Apply POSTs, restart-editable drafts and account erasure.
- Initial full CI found three storage assertions still expecting schema 28. Update the explicit migration catalogs/count to 29, rerun the affected upgrade/concurrency checks, and add a schema-28 preservation/idempotence test comparing every existing table before and after upgrade. This follow-up changes tests/documentation only; application/browser evidence is reused.
- Existing discovery/OpenRouter/retired-research/retry/profile tests passed as a focused 94-test group. Follow-up runs cover changed suggestion, manual-plan and navigation interactions; required PR CI supplies the full offline suite, packaging and Compose checks.
- Native 320px Chromium, enhanced 375px WebKit and 1440px Chromium browser flows cover generation, live refresh/native refresh, counts/cards, JSON/copy controls, editing, explicit application and retained user preferences. Check 200% text enlargement without document overflow. The existing profile browser checks also pass.
- Browser and provider tests use synthetic accounts and mocked transports. They do not consume real AI credit, ingest live jobs or send notifications. This is interface/resilience verification, not a live Luna quality benchmark or proof of market recall.
- An isolated branch stack was built through `scripts/develop.sh`, with a dedicated private bridge `10.233.52.0/24` because the host's default pools are occupied. Web binds only `127.0.0.1:8825`; worker has no published ports. Both services are healthy and `/healthz` answers successfully.
- Restarting both development containers preserved users, settings, encrypted credentials, presets, drafts and master-key bytes; schema version is 29. Representative idle usage was about 48 MiB web and 29 MiB worker, under 1% CPU each.

## Focused review

The current ChatGPT-authenticated Codex agent reviewed the diff and its worker, budget, provider, account-lifecycle, navigation, preset and deployment interfaces. This is a focused self-review, not an independent full audit. Found and resolved: invalid names could otherwise leave an unrenderable saved draft; final completion needed a write lock to serialize cancellation; generated tasks needed frozen model selection; new draft URLs/fragments needed navigation validation; already-applied drafts needed idempotent handling. No unresolved blocking findings remain. Record the attestation against the final exact commit through the existing infrastructure helper.

Production rollout/health and the full required CI outcome are recorded on the pull request after merge. Existing data, secrets and historical paid assessments are not rewritten by migration 029.
