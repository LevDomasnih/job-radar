# 0054: Explicit profile-based search suggestions

- Status: Accepted; location inference and query-count policy superseded by [0055](0055-explicit-discovery-preferences-and-split-notes.md).
- Date: 2026-11-15
- Search setup layout and action wording superseded by [0065](0065-profile-first-search-setup.md).
- Extends: [0042](0042-personal-discovery-and-workspace-completion.md), [0043](0043-reliable-discovery-and-private-presets.md), [0045](0045-profile-experience-and-expectations.md), [0053](0053-soft-product-review-and-equity-preference.md).

## Context

Users can describe their desired work but should not need Freehire query syntax to start collecting positions. A valid API query alone cannot establish useful breadth or relevance. Profile changes must continue to leave saved discovery plans and paid evaluation caches intact.

## Decision

Add **Suggest searches from your profile** to Search setup, with a link from Your profile. This is an explicit paid action, never part of profile saving, onboarding completion, scheduled runs, GETs or job evaluation. The first implementation uses the reviewed GPT-6 Luna OpenRouter route, the owner's credential and the existing per-task/monthly budget ledger. Changing the centralized generator model later does not change vacancy evaluation models or keys.

The worker handles an owner-bound `suggest_searches` task under existing one-active-task admission, cancellation, access revocation and restart interruption. A dedicated transactional intent stores a hashed, owner-unique POST nonce: resubmitting the same request returns its existing task even after completion. Limit fresh intents to ten/account/UTC day. Keep the normal pipeline run controls and Store.enqueue mode allowlist unchanged; only the suggestion endpoint can admit this work. No Telegram or email digest is produced.

Luna receives current title, background/skills, target roles, location notes, home country and existing enabled collection locations/modes. It does not receive credentials, email, education, salary, equity expectations, product preferences, criteria or private notes. These remain evaluation/user context, not generated hard filters. Treat profile text as untrusted data. A bounded schema admits one to three distinct searches with up to five plain title alternatives, optional reviewed category slugs and supported geography/work modes. Current title is not a ceiling and no source seniority filter is generated. Application code validates and compiles alternatives; the model cannot supply an endpoint, arbitrary parameters, headers, operators or credentials.

After one paid request, check each query through the existing agent-search client, using at most three samples each. Preserve its fixed origin, wire/schema bounds, ignored-filter checks, pagination validation, pacing and bounded retries. The whole task has a 180-second deadline. Source checks do not ingest jobs, establish discovery membership, evaluate matches or modify the active setup. Counts can overlap or be lower bounds; samples are current source results, not a recall measurement or AI-selected matches. Flag zero results and the 10,000-position query window without silently rewriting or broadening a query.

Persist the validated draft before source previews. An unavailable source makes the task partial and retains the draft; a known ignored filter/pagination mismatch blocks direct Apply. Failed/interrupted tasks with a saved valid draft can still be edited manually. Paid calls are never retried automatically. Known charges remain recorded and ambiguous failures retain reservations. Restart recovery never replays a running suggestion.

The preview has a readable purpose, terms, location/mode, counts and sample cards, plus expandable copyable JSON and concrete GET requests without auth headers. GETs only display persisted state. Live refresh uses the existing current-view mechanism; normal forms and refresh links work without JavaScript. The suggestion and its generated API requests remain private to the owner.

**Apply suggestions** rechecks live admission, terminal usable status, original relevant profile fingerprint and active-plan fingerprint under a write transaction. It explicitly replaces the active plan while merging current unrelated preferences. Stale or rejected-filter drafts require regeneration or **Edit queries**. Editing uses the existing manual plan form, optimistic save check and private preset controls. Applying does not enqueue collection or rewrite past results. Migration 029 adds only the private suggestion table; generic account erasure includes it through user_id.

## Consequences

- A completed profile yields an inspectable starting point, with source feedback and explicit user control.
- Search quality still depends on title vocabulary, source tagging and profile detail. There is no promise of complete market coverage.
- The existing worker can delay suggestions behind another user's active work; web navigation stays independent.
- Runtime configuration and secrets do not change. Tests use mocked AI/source transports; a real model-quality pilot remains an explicit operation.
