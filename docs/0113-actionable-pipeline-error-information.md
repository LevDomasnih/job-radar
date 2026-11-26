# 0113: Actionable pipeline error information

- Status: Accepted
- Date: 2026-11-26

## Context

Run diagnostics contain safe technical evidence, but users still have to infer which posting failed, whether recovery happened, and what to do next. An assessment failure followed by a spending stop can leave an incorrect Overview alert. Frozen retry guidance in historical run results can disagree with current attempt limits. Failed postings can appear beyond the first results page, and discovery coverage omits its recorded failure reasons.

## Decision

- Give a run/monthly budget stop precedence over an earlier assessment failure in website and Telegram explanations. Persist `budget_reached` for new runs and derive it from `stop_reason` for older runs. Budget stops do not create failure emails; qualifying match digests remain eligible. Link each Overview alert to settings relevant to that failure.
- Lead run details with successful/reused/failed assessment counts and named posting outcomes. Link each affected posting directly to its results page and anchor, regardless of pagination. Preserve ranking order and historical assessments. Explain rejected model output using safe diagnostic codes, and show technical requests in a closed native disclosure below the results.
- Persist a fixed `queue.recovery_status` in run snapshots: recovery waiting/succeeded/failed, no longer required, or skipped for recovery spending/attempt allowance, lifetime attempts, unconfirmed accounting, personal decisions or an early stop. Preserve the existing admission limits and accounting rules. Recovery admission exceptions carry fixed reason codes into this field. Older snapshots use available parent/child diagnostics without inventing a recovery outcome when evidence is missing.
- Separate the historical assessment outcome from a clearly labeled **Current status**. Read current owner-scoped Inbox state for affected postings, honoring completed assessments, decisions, closed/aged postings, settings changes, cooldowns and attempt limits. Never rewrite saved snapshots or start work on a page read. Current position links lead to existing retry controls and charge acknowledgements.
- Show a safe cause and next step beside each failed search in Discovery coverage. Treat historical error strings as untrusted: map only recognized source error codes and HTTP statuses to fixed copy, with a generic fallback. Never render raw exceptions, request URLs or source credentials. Use a mode-appropriate empty state when no assessments were saved.

## Consequences

Run information distinguishes execution stops, individual assessment failures, historical recovery and current eligibility. Existing JSON fields need no schema migration. Error pages perform an additional read of current owner-scoped Inbox state; prepared reads reuse the existing baseline cache. No paid retry, discovery, delivery or scheduling policy changes. Focused mocked tests cover contradictory alerts, stale history, pagination, recovery admission reasons and safe source failure explanations, with native/enhanced mobile and desktop browser checks.
