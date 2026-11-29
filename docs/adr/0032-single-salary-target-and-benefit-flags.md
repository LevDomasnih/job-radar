# 0032: One base salary target and separate benefit flags

Status: Accepted. Extends [0012](0012-verified-assessments-and-stage-caches.md). Supersedes the two-ended personal salary target in [0005](0005-account-owned-evaluation-and-secrets.md); source salary ranges remain unchanged.

Date: 2026-11-12

## Context

A personal salary maximum implies an unnecessary ceiling. The user wants a single minimum annual base salary target that can sit inside or below a vacancy's salary bracket. Cash bonuses and employee equity are separate information and must not fill a base salary shortfall or become hidden scoring factors.

## Decision

- Keep `salary_min`, labeled “Minimum base salary target,” in setup/preferences and candidate context. Remove the personal maximum from live settings, forms and the shipped CLI profile. Accept/discard the exact retired key when reading historical settings; reject unrelated unknown settings as before. Migration 019 removes only the live profile key, preserving minimums, criteria/weights, credentials, manual corrections and original run/evaluation configurations.
- Compare only explicitly identified annual base pay in the target currency. A disclosed upper bound at/above the target qualifies even when the lower bound is below it; an entire bracket or lone lower bound above target also qualifies. Built-in compensation fit scores 10 for this condition and 0 when a known upper bound is below target. A lone lower bound below target, invalid/inverted ranges, missing/unspecified/total/monthly/foreign pay remain unknown. Do not convert or estimate. Zero makes the default rating dormant; numeric manual corrections retain priority. This rating does not itself reject jobs.
- Add independent typed `bonus` and `equity` assessment fields: yes/no/unknown, confidence, reason and posting evidence. Conditional eligibility counts as yes with the condition stated. No requires explicit absence; silence/ambiguity stays unknown. Cash incentives and employee ownership are distinct. “Bonus points,” DEI language, public listing and financial-market/product references do not establish a benefit.
- Extract both flags within existing Jev/text requests, with no separate provider call. Keep question IDs outside the user-criterion namespace. Validate known values against posting references (`p1+`), excluding metadata/company sources; missing/unsupported fields stay unknown. Citation validation does not independently verify a model's interpretation. Evidence and confidence are visible for review.
- Show separate flags on inbox/run cards, detail/history evidence and new Telegram digests/exports. Flags do not affect ranking/coverage or cause exclusion. Old snapshots and stored deliveries stay unchanged. Rule-only processing leaves flags unknown until assessed; no paid work starts on migration/profile save.
- Bump evaluator/screening versions to 3.5/2.5, retaining old results as history. Extend Jev's offline estimate for the extra questions; actual byte-based atomic reservation and existing request/output caps remain in force.

## Consequences

For a €120k target, €100k–140k and €140k–170k qualify; €100k–110k does not. Unspecified source pay still cannot establish base pay. Existing assessments need explicit processing to populate the new facts. Benefit labels can be mistaken; quotes are provided for inspection, and unknown does not assert absence. No company research, currency conversion, provider expansion or automatic spending is introduced.

[Verification](../../reports/compensation-verification-2026-11-12.md).
