# Job notifications

Open **Connections & budget → Notifications** and enable **Email**, **Telegram**, both or neither. Save your choices. Evaluation results always remain in the website.

Email uses your verified sign-in address. You do not supply an email API key or grant Gmail access. The service operator configures outgoing email. Save your own bot token under **Connections**, then link the private chat under **Telegram** to use that channel. Linking preserves your automatic delivery choice; bot commands can be used separately.

Enabled Telegram reports every evaluation/pipeline run, including no new matches or a failed run. Email sends new qualifying results and actionable failure alerts, including failures with no matching positions. Failure alerts are limited to one message per account every rolling seven days, across all causes and API keys. Ordinary successful-run vacancy digests keep their existing frequency. The common filters control minimum match, maximum jobs and inclusion of jobs needing review; they do not hide failure alerts. Channels track previously notified positions independently. A job accepted by Telegram can still appear in email, and vice versa. Pending/unknown email sends reserve those same job versions so another run does not silently replay them.

Emails include full summaries, match/review states, bonus/equity flags, evidence coverage, original postings and links to that run's saved results. Links require your normal account session. The footer has notification preferences and a visible **Unsubscribe** button. Unsubscribe works without sign-in, asks for confirmation and stops automatic email while preserving Telegram and scheduling. Requested registration emails remain available. See the [illustrative email](../tests/fixtures/email-digest-preview.html); it uses synthetic companies and inactive example links.

Under **Runs & delivery**, email and Telegram have separate histories. **Accepted** means the mail provider accepted submission, not that the message reached an inbox. Known transient SMTP failures retry up to three times. **Delivery unknown** may already have arrived; check before retrying and acknowledge the possible duplicate. Retry preserves the original digest and makes no AI call. Failed/cancelled email can be retried once email is enabled and its original recipient is still your verified account address. Failure-alert retries also obey the seven-day cap, including after uncertain sends.

Opting out cancels queued emails; an in-flight send may finish. Unchanged job versions are not announced again merely because you toggle channels. Twenty-four new digest intents per account may start sending per rolling day; extra work stays queued. Manual retries have a five-request/15-minute limit. Verification and approval mail are separate.

An explicit private bot `/run` asks for its completion reply even when automatic Telegram delivery is off. It does not change saved channel preferences or send quiet email messages. No notification channel starts a new AI evaluation or schedules collection by itself.

For recurring execution, configure your [pipeline schedule](scheduling.md).

Expired or rejected OpenRouter keys, insufficient credit and exhausted provider budgets have explicit actions in run details, Telegram and eligible weekly email. Overview highlights the latest completed run when it needs attention. A broken Telegram token cannot carry its own alert; email and the website remain available. User cancellation and normal application-budget/job-limit stops do not create failure alerts.

Create a separate regular [OpenRouter API key](https://openrouter.ai/settings/keys) for this app, with a small provider spending limit and an expiry date. Never supply a management key. The app's run/monthly limits are estimates and do not replace the key's provider limit. Saved API keys are encrypted against database-only disclosure; a full VM compromise can also expose the local master key. See [the storage and alert contract](0075-actionable-run-failure-alerts.md).
