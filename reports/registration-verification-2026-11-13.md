# Registration verification — 2026-11-13

Scope: email-first registration, Google admission, administrator access controls and worker-owned SMTP delivery. Synthetic accounts, temporary databases and mocked network transports only; no live messages, paid AI or Telegram requests.

## Evidence

- 23 focused ownership/delivery tests: initial requests cannot set passwords/admin/access; uniform responses; read-only scanner GET; clean URL; secure path-scoped proof cookie; origin/CSRF checks; matching bounded passwords; single use/expiry; concurrent requests/completions; replacement of preclaimed passwords/Google links/sessions; admin approval/re-enable gates and rejection/reopening; resend cooldown/daily limits; encrypted purpose-bound payloads; terminal cleanup/missing-key refusal; bounded retries and ambiguous-send recovery; completion during SMTP cannot revive a consumed proof; mail progresses during an active job run; stopped sender detection and join.
- 81 existing Google, approval-email, session, storage and application-state tests passed. After the final worker/header changes, reran the affected 23 new + 26 approval-email tests (49 passed); unchanged Google/session/storage results were reused. Required PR CI runs the complete offline suite, packaging and Compose checks.
- Two Chromium journeys, 390px and 1440px: email-only request → simulated cross-site webmail link → password/confirmation → waiting screen → admin approval/email intent; then mocked Google signup/approval/sign-in and account setup. Check-email, password and admin layouts have no document overflow at 100% and 200% text. Screenshots inspected locally under `/tmp/job-radar-registration-browser/`; they contain synthetic addresses and no bearer tokens.
- The browser test exposed Strict-cookie withholding across a cross-site redirect and null-Origin POSTs under `no-referrer`. The final proof cookie uses SameSite=Lax, the bearer redirect suppresses referrers, and the clean form retains the default same-origin policy plus CSRF/origin validation. The same test covers this interaction permanently.
- A pre-existing export-header overflow at 200% text was corrected by allowing the shared header to wrap.
- A separate loopback Docker branch stack uses `.env.example`, no account bootstrap and no production credentials. Both services pass readiness checks; anonymous private routes remain inaccessible and private pages retain no-store headers.

## Operational boundaries

SMTP acceptance does not prove inbox delivery. Definite transient failures retry at most three times; ambiguous sends are never automatically replayed. Fresh verification intents remain bounded and cannot invalidate another unused link before completion. Registration requires working service email, while authoritative Google identities can reach approval without it. No new environment fields are required.

Migration 020 is additive: one proof/outbox table and indexes. It performs no user backfill, credential change, activation or bulk email. Both live databases were checked before release: only their operator administrators exist, with zero ordinary users or active runs. Preserve those administrators, original databases/master keys, provider credentials and completed history. Production deployment takes the usual private DB/key backup; private before/after fingerprints verify preservation during rollout. No ordinary-user grace period is needed.
