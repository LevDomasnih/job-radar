# 0011: OpenRouter as the sole AI provider

- Status: Accepted
- Date: 2026-11-09
- Supersedes the provider-selection portions of [0006](0006-durable-budgeted-ai-and-delivery.md) and [0010](0010-development-bootstrap-and-openrouter.md).

## Context

The user prefers a single AI provider and fewer credentials/settings. Direct TypeSafe and Gemini adapters duplicate OpenRouter routing and require unnecessary provider-specific configuration.

## Decision

Use only the account-owned encrypted OpenRouter credential for both Jev System One calls and schema-constrained text calls. Remove direct-provider adapters, credential routes/cards, provider selection and obsolete development environment fields. Keep the reviewed model choices, route price ceilings, evidence validation, budgets, no automatic paid retries and rules-only operation. Rename the old Gemini screening mode to the provider-independent `llm` value and the evaluator's text adapter accordingly. Telegram and optional freehire credentials serve separate notification/source functions.

Apply forward-only migration 003 to current user settings and queued run settings. Remove retired provider/model fields and map `gemini` to `llm`; preserve criteria, weights, budgets and OpenRouter model choices. Preserve accounts, notes, stored encrypted credentials, assessments and completed run/configuration snapshots. Retired tokens cannot authorize new calls or be managed through the former routes. No token is converted into an OpenRouter key.

Bump the evaluator version to 2 so old results are visibly stale rather than reused across the provider change. They remain in history. Only explicit user runs request new evaluations; deployment/provisioning never creates paid work. Existing users need to save an OpenRouter key before using AI.

## Consequences

Each account needs one AI key, with a single provider interface and simpler development configuration. Existing plaintext environment files should drop the three retired fields and rename `TEST_SCREENING=gemini` to `llm` if used. The dashboard retains the choice of rules, Jev or one-pass text evaluation and the choice of text model. Historical snapshots can still mention former providers; these are audit data, not active support. Old encrypted secret rows are retained without a destructive cleanup. Returning to an older release requires assessing its settings compatibility or restoring the pre-migration backup; migration is forward-only.
