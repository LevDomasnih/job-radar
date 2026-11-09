# Telegram digests

Each digest shows clear match/review labels, full AI summaries, available technical-fit/growth ratings and evidence coverage. Bold titles and named links replace raw URL blocks. Long digests continue in numbered messages; summaries are not cut at an arbitrary character count. The configured item limit and notification filters still apply.

**Open run results** opens the corresponding Job Radar run. Sign in with the account that owns the run. The page keeps that run's assessment snapshots, including cached results and the selections of notification-only runs. Changing preferences or rerunning a job later does not rewrite those snapshots. Each View assessment link opens the right vacancy within that run, including across pages. Current vacancy opens the latest view separately. Older runs may have no saved snapshots.

The production worker uses `JOB_RADAR_PUBLIC_ORIGIN=https://jobs.valeriizhyla.com`, configured in `compose.public.yaml`. Private local deployment defaults to `http://localhost:8805`. Branch containers use their own loopback port through `compose.development.yaml`. A development run ID does not belong to the production database; access those links through your private development connection. Never substitute the production hostname for development links.

A delivery records how many messages Telegram accepted. On failure, sending stops. In Runs & delivery, retry resumes the existing digest after the last confirmed page. An uncertain request might already have arrived; acknowledge the possible duplicate before retrying. A retry does not evaluate jobs or build a new digest. The original digest's run-results link remains valid. No automatic retries or scheduled bot commands are enabled.

Existing per-account bot tokens, destination settings, filters and deduplication remain in use. Starting the bot enables direct messages; use your personal chat ID rather than the bot's own ID. Tokens stay encrypted and are never placed in result URLs.

[Illustrative preview](../reports/telegram-digest-preview.html) and [example Telegram payloads](../reports/telegram-digest-preview.json) use synthetic vacancies. They are not screenshots or delivery receipts from a real Telegram client. Formatting and text limits follow the [Telegram Bot API](https://core.telegram.org/bots/api#formatting-options).
