# 0105: Stay in place on run actions and route bot/digest links to Overview and Job pages

- Status: Accepted
- Date: 2026-11-22

## Context

Previously, starting or retrying work (`POST /runs` from Overview, Job Detail, or `/runs`; `POST /email-deliveries/{id}/retry`) always redirected the user to `/runs/{run_id}`, and secondary surfaces (Overview's `In processing now`, `View active run →`, Inbox's `View active run →`, Job Detail's `View active run →`, Telegram `/run`, `/history`, Telegram digests, and Email digests) also routed users into `/runs/{run_id}`. Users starting a run from Overview or re-evaluating a job expect to see live progress in place rather than being redirected to a separate run log page, and want `/runs/{run_id}` reserved for explicitly selecting a run from Overview or the Runs menu.

## Decision

1. **Stay in place on run actions (`run_routes.py`, `overview.html`, `detail.html`, `runs.html`, `_email_deliveries.html`)**:
   - `POST /runs`, `POST /runs/{run_id}/cancel`, and `POST /email-deliveries/{id}/retry` accept a validated local `return_to` path (via `navigation.destination`), defaulting to `/jobs/{target}` for single-job runs, `/overview` for account runs, `/runs` for cancellations, and `/runs?view=email` for email retries.
   - **Overview** keeps the user on `/overview`, live-refreshing the header (`Cancel run` ↔ `Run pipeline`), Inbox decision counts (`In processing now` always linking to `/?view=pending`), and the **Pipeline** card (`Run in progress` + live `Latest runs`).
   - **Job detail** keeps the user on `/jobs/{job_id}`, showing an inline `Evaluation in progress…` tag and live-refreshing the assessment panel until completion.
   - **Runs page** keeps the user on `/runs`, live-refreshing run controls and history in place.
   - **Inbox** omits `View active run →` from its header.
2. **Route Telegram bot, Telegram digests, and Email digests away from `/runs/{run_id}` (`bot.py`, `telegram.py`, `email_digests.py`)**:
   - Telegram `/run` and `/history` buttons/links point to `/overview` (`Open Overview →`).
   - Telegram and Email digests link each vacancy's **View assessment** directly to `/jobs/{id}` and the primary action button (including failure alerts) to `/overview` (`Open Overview →`).
3. **Preserve explicit run selection**:
   - Selecting a run from **Overview → Pipeline → Latest runs**, **Overview → Review run →** (failure alert), or any row in the **Runs** menu (`/runs`) continues to open `/runs/{run_id}`.

## Consequences

- Starting a pipeline on Overview or re-evaluating a position on its detail page keeps the user in their working context with live status updates.
- Digests take users straight to actionable job detail pages (`/jobs/{id}`) or `/overview`, while `/runs/{run_id}` remains cleanly accessible whenever explicitly chosen from Overview or Runs.
