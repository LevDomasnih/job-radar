# 0122: Cooperative deployment drain, graceful web cutover, and resilient note autosave

- Status: Accepted
- Date: 2026-11-29

## Context

Previously, production releases checked for any `queued`, `running`, or `cancel_requested` runs and deferred immediately. As concurrent usage and recurring schedules grow, that approach creates two problems:

1. **Deploy starvation:** `worker` continuously fires `scheduling.tick()` and claims new runs while `web` accepts `POST /runs`, so releases can defer repeatedly even though `queued` runs are durable SQLite rows that survive a restart cleanly.
2. **Abrupt web cutover:** Replacing `web` without a graceful HTTP shutdown timeout, Caddy request buffering, or client-side note autosave retries exposes active users to brief `502 Bad Gateway` failures during the 3–5 second container swap.

## Decision

1. **Cooperative maintenance/deployment drain (`platform/maintenance.py`)**:
   - Store drain state in `app_settings` (`deploy_state` JSON: `state='draining'`, `reason`, `started_at`) without adding a new table.
   - Distinguish **in-flight work** (`app_runs` in `running`/`cancel_requested` plus `sending` rows across mail/Telegram outboxes) from **durable queued work** (`app_runs.status='queued'`), which safely survives restarts and is claimed immediately once the new worker boots.
   - While draining, `worker` keeps heartbeats alive (`status='drained'`), skips `scheduling.tick()`, `store.claim()`, `account_deletion.purge_one()`, and new `mail_cycle()` claims, letting any currently executing pipeline or in-flight delivery complete cleanly.
   - Suppress the `runs_queue_stuck` health alert while drain mode is intentionally active.
2. **CLI release primitives (`cli.py`) & graceful container shutdown (`compose.yaml`)**:
   - Add `job-radar drain [--start | --wait [--timeout 960] | --cancel | --status]` so release automation (or operators) can enter drain mode, wait cooperatively for in-flight work to finish (exit `0` when drained, `2` on timeout/cancel), and resume cleanly.
   - Add `job-radar migrate` to apply forward-only SQLite migrations on the new image after backup and before starting new containers.
   - Pass `timeout_graceful_shutdown=15` to `uvicorn.run` in `job-radar serve` and set `stop_grace_period: 25s` on `web` in `compose.yaml` so in-flight HTTP requests and the Telegram command listener drain cleanly.
   - Document Caddy `lb_try_duration 15s` / `lb_try_interval 250ms` reverse-proxy buffering in `docs/deployment.md` so the 3–5s `web` container swap completes transparently without user-visible `502` responses.
3. **User & administrator UX polish**:
   - Display a calm, subtle notice banner (`data-deploy-draining`) in `base.html` for signed-in users while draining (users can keep browsing, saving notes, and queuing runs).
   - Add bounded transient-failure retries (`429`/`502`/`503`/`504` and network errors; 2.5s then 5s backoff, keeping edits unsaved in the editor) in `web/static/note-editor.js`.
   - Expose live drain state, in-flight counters, and a recent-auth-guarded **Pause new runs for maintenance** / **Resume normal processing** control (`POST /admin/maintenance/drain`, audited in `admin_operation_events`) under **Administration → System health**.

## Consequences

- Running pipelines and in-flight email/Telegram deliveries finish cleanly without being interrupted or starving deployments when other users queue runs.
- Active browser users experience a brief transparent pause instead of `502` errors or lost note edits during container swaps.
- Host-side Caddy and `/usr/local/libexec/job-radar-release` adoption is opt-in and documented in `docs/deployment.md`.
