# Run automatically

Open **Connections & budget → Schedule**, choose **Automatic** or **Manual only**, set **Run every** (`1–8760` **Hours** or `1–365` **Days**) and save. The first automatic run starts as soon as all required saved setup is ready, then repeats at that interval. The page shows the next run time in UTC and links to the last scheduled run. Switching to **Manual only** stops future work and cancels a scheduled run that has not started.

Each scheduled run collects vacancies, evaluates pending jobs and uses your notification choices. **AI & spending** controls jobs evaluated per run, per-run spending and the monthly budget. Qualifying results remain available in the website without a result-count cap. Notification size is configured separately.

The service waits for your current run to finish and requires an active approved account, completed CV + target role profile, an initialized search plan, an OpenRouter key and non-zero budget when AI is enabled, and valid destinations for any enabled notification channel. The schedule displays a reason when blocked. Hours mean 1-hour intervals and days mean 24-hour intervals. Worker downtime delays work; missed intervals are not replayed in a burst. Changing the interval starts a new countdown; saving it unchanged preserves the next time.

Enabled Telegram reports each evaluation/pipeline run, even without new matches. Email only sends new jobs that pass your notification filters. See [notification settings](notifications.md).

Administrators can place a separate schedule pause. Your settings cannot clear it; manual runs remain available while your account is active. Releasing the pause restarts an enabled schedule after one interval. See [administrator operations](admin-operations.md).
