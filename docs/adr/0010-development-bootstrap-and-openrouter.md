# 0010: Explicit development bootstrap and unified AI routing

- Status: Partially superseded by [0011](0011-openrouter-only.md) (AI routing); development bootstrap remains accepted.
- The unchanged-screening-summary policy is superseded by [0012](0012-verified-assessments-and-stage-caches.md).
- Date: 2026-11-08
- Extends [0005](0005-account-owned-evaluation-and-secrets.md), [0006](0006-durable-budgeted-ai-and-delivery.md) and [0008](0008-reviewed-public-deployment.md).

## Context

The user requested one provider for Jev and inexpensive LLMs, plus a test user's email, password and tokens in the existing `.env`. Normal account credentials must remain separate and private.

## Decision

Support OpenRouter as an explicit per-account alternative to direct TypeSafe/Gemini. One encrypted OpenRouter key serves Jev System One calls and schema-constrained chat calls. Offer reviewed model choices including Luna, DeepSeek, GLM and Qwen, with text routing price ceilings and no automatic fallback/retry. Include active provider/model choices in semantic caches; preserve existing direct-provider cache keys and settings defaults. Keep the original budget, evidence and tenant boundaries.

Add an opt-in `bootstrap-test-user --env-file` command and development Compose tools service. A private `.env` supplies whitelisted test fields with interpolation disabled. The bootstrap container has no network and receives the file as a read-only secret mount. Only its owned development identity may be updated; normal accounts cannot be adopted. Password changes revoke that identity's sessions, blank credentials preserve stored values, and updates are transactional. Refuse non-development/public/unsafe data paths, active work, missing encryption keys and disabled users. Production never mounts or starts bootstrap. No calls/messages are triggered by provisioning.

## Consequences

Development is reproducible without copying production data or user tokens, and ordinary dashboard users can choose a unified provider too. Development operators can decrypt their own development credentials through the shared dev key, as before. Plaintext `.env` requires private permissions and remains ignored/excluded from images. Model catalogs and pricing need reviewed updates; live provider quality and billing are unverified until an explicit real-key pilot. This does not change subscription-backed Codex code reviews into API-billed reviews.
