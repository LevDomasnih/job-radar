# Run automatically

Open **Connections & budget → Schedule**, enable **Run automatically**, choose **Run every, days** (1–365) and save. The first run is one interval after saving. The page shows the next time in UTC and links to the last scheduled run. Disabling stops future work and cancels a scheduled run that has not started.

Each scheduled run collects vacancies, evaluates pending jobs and uses your notification choices. **AI & spending** controls jobs evaluated per run, per-run spending and the monthly budget. Qualifying results remain available in the website without a result-count cap. Notification size is configured separately.

The service waits for your current run to finish and requires an active approved account, completed profile and an OpenRouter key when AI is enabled. The schedule displays a reason when blocked. Days mean 24-hour intervals. Worker downtime delays work; missed intervals are not replayed in a burst. Changing the interval starts a new countdown; saving it unchanged preserves the next time.

Enabled Telegram reports each evaluation/pipeline run, even without new matches. Email only sends new jobs that pass your notification filters. See [notification settings](notifications.md).

Administrators can place a separate schedule pause. Your settings cannot clear it; manual runs remain available while your account is active. Releasing the pause restarts an enabled schedule after one interval. See [administrator operations](admin-operations.md).
