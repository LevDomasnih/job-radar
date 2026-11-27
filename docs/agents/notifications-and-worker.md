# Worker, scheduling, email, Telegram and failure alerts

Read this guide before changing the background worker, schedules/execution choice, SMTP/email digests, unsubscribe proofs, Telegram digests/bot commands, or run failure alerts.

## Key modules

- `src/job_radar/platform/worker.py` — exclusive single-worker lock, heartbeat, run execution, independent single mail thread, interruption handling.
- `src/job_radar/platform/scheduling.py`, `readiness.py` — explicit execution choice, hourly/daily schedules, shared saved-setup readiness, atomic enqueue and overlap guards.
- `src/job_radar/platform/mail.py`, `email_digests.py`, `unsubscribe.py` — operator SMTP/TLS transport, verified-address digest outbox, multipart MIME, access-free opt-out proofs.
- `src/job_radar/platform/telegram.py`, `telegram_transport.py`, `notifications.py` — escaped Telegram HTML, bounded pages, byte/time-bounded transport, notification selection/delivery.
- `src/job_radar/platform/bot.py` — opt-in private command authorization, per-bot polling/cursors, atomic run/reply intents, web-entrypoint listener lifecycle.
- `src/job_radar/platform/run_alerts.py` — credential-free actionable run failures and rolling 7-day failure email alerts.
- `src/job_radar/platform/diagnostics.py`, `telemetry.py`, `rate_limits.py` — 60s worker health evaluator, deduplicated email-only admin alerts (`ADMIN_ALERT_EMAIL`, optional `ADMIN_HEALTH_DIGEST_UTC_HOUR`), hourly retention pruning, shared public Freehire query cache (`source_query_cache`) and global provider pacing/cooldown coordination (`provider_rate_limits`).

## Durable single worker

- Own exactly one durable worker per database (`worker.py`). On restart, interrupt active runs rather than replaying them. `store.claim()` orders interactive runs (`priority=0`) ahead of scheduled runs (`priority=1`), respects `not_before` deferrals, and skips `collect`/`pipeline` during active Freehire cooldowns while allowing `evaluate`/`notify`/`suggest_searches` to proceed ([0119](../0119-provider-rate-limiting-and-query-cache.md)). Runtime schedules apply deterministic non-negative jitter (up to 30m) and backpressure at 25 queued scheduled runs.
- Collection callbacks check access and run cancellation state between requests, pages and segments and interrupt retry/pacing waits while preserving committed results and charges; in-flight requests may finish ([0040](../0040-admin-operations-and-cooperative-stop.md)).
- Keep delivery intent and status durable; never automatically replay uncertain SMTP or Telegram sends without explicit duplicate acknowledgement.

## Explicit execution choice and scheduling

- Overview setup requires an explicit manual-only or automatic execution choice ([0083](../0083-explicit-execution-choice-and-setup-ready-start.md)). Suggest "Automatic every 1 day" without `GET` writes; saving an automatic schedule sets `first_run_pending=1` with `next_run_at=NULL`, and the worker never auto-starts the first pipeline until the user explicitly confirms on Overview (**Start first pipeline & activate schedule**, posting `mode=pipeline` to `/runs`, which enqueues the first pipeline and activates the recurring schedule atomically via `record_manual_pipeline`).
- Schedules (`pipeline_schedules`, [0039](../0039-scheduled-pipelines-and-email-opt-out.md), [0083](../0083-explicit-execution-choice-and-setup-ready-start.md)):
  - Serviced by the exclusive worker; atomically enqueue one owner pipeline with current settings and advance cadence.
  - Guard admission, search initialization/setup readiness, AI credentials, admin holds, live spending limits and active-run overlap. Delay blocked users and never replay missed intervals (no catch-up or paid retries).
  - Preserve unchanged cadence on edits; disabling cancels only queued scheduled work. Routine schedule edits do not require step-up password re-auth ([0096](../0096-modal-reauth-for-sensitive-actions.md)).

## Email transport, digests and opt-out

- Only the single `worker` receives SMTP credentials (never `web`); its single mail thread owns a separate `Store`/`Vault`, runs independently of job runs and is joined before releasing the worker lock ([signup-and-email.md](../signup-and-email.md)).
- Require verified implicit TLS or STARTTLS; never log SMTP replies or credentials. Missing SMTP config retains queued mail. Bound definite transient retries to 3; mark interrupted `DATA`/sending uncertain and require explicit duplicate acknowledgement before retry. Provider acceptance is not inbox delivery.
- Email digests (`email_digests`, `email_notified_jobs`, [0038](../0038-independent-email-and-telegram-digests.md)):
  - Default off; target only the active approved account's current verified sign-in address.
  - Keep opt-in/address rechecks, independent Telegram vs email deduplication and material-version reservations for queued/sending/uncertain mail.
  - Commit run completion and the email intent together (no nested commit inside enqueue). Claim mail after terminal runs, checkpoint acceptance and notifications together and never replay uncertain SMTP.
  - Opt-out or disabling cancels queued email; retries preserve the original payload and require uncertainty acknowledgement. Bound fresh digest attempts to 24/account/day and explicit retries to 5/15 minutes.
  - Notification preferences must never enter AI cache keys.
- Unsubscribe (`platform/unsubscribe.py`, [0039](../0039-scheduled-pipelines-and-email-opt-out.md)): every outgoing email includes a visible unsubscribe action with a purpose/account/address-bound, access-free proof. `GET` is read-only and strips the proof into an `HttpOnly` scoped cookie; `POST` validates anonymous CSRF/origin and cancels queued mail without changing Telegram, schedules or sessions. Public registration requests cannot clear suppression.

## Telegram linking, digests and private bot commands

- Telegram linking ([0095](../0095-managed-telegram-bot-lifecycle.md)): saving a Telegram bot token runs a read-only `getMe` check, creates a hashed one-use 10-minute nonce bound to the account and current bot, and surfaces the one-click Start link immediately (also available on the Connections card and Telegram tab). Accept only fresh genuine private `/start` messages, reject controller collisions, enable both `telegram_commands_enabled` and `telegram_enabled`, and commit cursor, binding and welcome reply intent atomically. Expired, replayed, inactive or changed-token links never bind. Refresh `setMyCommands` once per listener startup and omit non-HTTPS URL buttons on localhost dev origins.
- Telegram digests (`platform/telegram.py`, [telegram-digests.md](../telegram-digests.md), [0105](../0105-stay-in-place-run-actions-and-overview-digest-links.md)): render concise escaped Telegram HTML and complete summaries across bounded pages (omitting pipeline counters, evidence coverage, `Provisional`, and `No`/`Unknown` benefit flags); link per-job `View assessment` directly to `/jobs/{id}`, `/history` entries to `/runs/{id}`, and primary/bot buttons (`/run`, digests, and email digests/failure alerts) to `/overview`; stay silent on scheduled runs with 0 new matches and no actionable failure (manual runs still report `No new matches.`); checkpoint accepted pages; mark jobs notified only at their final page. Retry the original delivery explicitly without generating another digest; preserve old plain-text payloads; never replay uncertain sends without acknowledgement.
- Web command links and worker digests must use the same deployment origin (`JOB_RADAR_PUBLIC_ORIGIN`); development IDs must never link to production.
- Private bot commands (`platform/bot.py`, [telegram-commands.md](../telegram-commands.md)):
  - Opt-in; authorize current active accounts by bot token + positive private controller ID; fail closed on ambiguous routing. Never enable polling for the same bot in multiple deployments; preserve existing webhooks.
  - Persist offset, command, run and reply intent atomically; enforce active-run and cooldown guards; ignore stale, forwarded, group and edited commands (tolerating up to 5s NTP clock skew while preserving strict `activated_at` backlog rejection). Recheck binding before replies; never replay uncertain replies.
  - The listener runs under `job-radar serve` (not `worker`) with a separate connection and exclusive `.telegram.lock`, joined completely before releasing the lock. During deployment, stop `web` before checking active work, then stop `worker` so command acceptance drains first.

## Actionable run failure alerts

- Pipeline stage bounds and component quality ([0114](../0114-collection-isolation-and-evaluation-quality-guards.md)): collection has a 300-second pipeline sub-deadline within the 900-second run. Retained jobs can be evaluated after collection stops. Invalid optional assessment components produce fixed unavailable-detail notices in web/email/Telegram, never a paid recovery or failure email solely for that component; core assessment failures retain existing recovery/billing policy.
- Run explanations ([0113](../0113-actionable-pipeline-error-information.md)): `run_alerts.failure_code(progress)` gives `stop_reason=budget` precedence over earlier posting errors, including historical records. Persist `budget_reached` on new budget stops and use consistent web/Telegram guidance; these expected application limits never create failure emails or suppress eligible match digests. Record safe recovery outcome/skip codes in result snapshots without changing retry admission or accounting.
- Assessment recovery ([0112](../0112-stable-assessments-and-bounded-recovery.md)) runs once after unaffected postings with fresh atomic reservations; never replay after worker interruption. Web/email/Telegram share completed-with-issues vs stopped-early labels; `assessment_stopped` reports the three-failure circuit. Successful recoveries clear the assessment failure alert; individual failures retain eligible digests.

- Follow [0075](../0075-actionable-run-failure-alerts.md) and [0103](../0103-confirmed-openrouter-402-diagnostics-and-email-gating.md): emit credential-free actionable failure guidance with revision-bound key status. Classify HTTP `402` strictly from documented OpenRouter metadata (`openrouter_credit`, `openrouter_limit`, `openrouter_busy`, or unconfirmed `openrouter_payment_rejected`); perform at most one bounded pre-flight retry (reusing the same ledger/attempt) on unbilled `openrouter_in_flight_budget` after `Retry-After`, and suppress failure alert emails for transient/unconfirmed 402s (`openrouter_busy`, `openrouter_payment_rejected`) so 402 emails fire only on confirmed exhausted budget.
- Send at most once-per-run Telegram alerts (Telegram also reports quiet/failed evaluation runs) and owner-global rolling 7-day failure emails through the existing opt-in outbox (without requiring selected jobs). When the 7-day failure-email cap is active on a partial run that also produced qualifying matches, strip `failure_code` and still deliver the match digest.
- Reserve pending mail and persist transport-attempt time before SMTP; preserve uncertainty, unsubscribe, live admission and owner erasure guards. Expected app limits (e.g., budget caps) and cancellations do not alert; never start implicit work or paid retries.
- Admin operational alerts ([0118](../0118-system-health-telemetry-and-admin-alerts.md)): `worker` runs `diagnostics.evaluate_health()` every 60s and `mail_loop` sends deduplicated `firing`/`reminder`/`resolved` emails to `ADMIN_ALERT_EMAIL` via operator SMTP (`worker` only, never `web`), capped at 4/hour and 12/24h with `sending → uncertain` recovery on restart. Single-user credential/budget failures never page the admin.
