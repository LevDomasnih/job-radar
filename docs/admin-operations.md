# Administrator operations

Open **Administration → Operations**. Search by email and select the last 7, 30 or 90 days, or all time. Totals reflect the selected search/window across all pages; each page shows up to 25 accounts.

Pipeline outcome counts cover full pipelines. Other tasks, jobs evaluated and AI usage are shown separately. **Reported AI cost** uses recorded charges; **Unconfirmed reservations** remain separate until usage is known. Reported token counts omit unavailable counters. These are operational totals, not a provider invoice or a count of unique jobs. Current work and schedule state remain visible even outside the selected time window. Job details, credentials, prompts and private notes are not exposed.

- **Pause schedule:** stops future scheduled work and cancels a scheduled run still queued. Manual runs remain available. Users cannot remove this administrator hold.
- **Release schedule pause:** preserves the user's scheduling choice. An enabled schedule next runs after its configured interval; a manual-only account stays manual-only.
- **Cancel run:** cancels queued work or asks running work to stop. Completed results and charges are retained. Collection checks cancellation between requests and during retry waits; an in-flight request may finish.
- **Disable account:** signs out all devices, blocks access/new paid work, cancels queued work/mail, requests cancellation of running work and pauses scheduling. Reenabling access does not resume automation until the administrator releases its pause. Your own administrator account cannot be disabled through this screen.

Control actions require recent authentication and are recorded with actor, target and time. Stale controls refresh the page rather than replaying an action. Active run status updates without a full reload while the view is visible and no form has unsaved edits.

Open **Administration → System health** (`/admin?view=health`) for a read-only overview of service heartbeats, active/resolved admin alerts, delivery outbox backlogs, run failure codes and recent sanitized system events. Configure `ADMIN_ALERT_EMAIL` (and optional `ADMIN_HEALTH_DIGEST_UTC_HOUR`) with operator SMTP to receive email alerts outside the dashboard.
