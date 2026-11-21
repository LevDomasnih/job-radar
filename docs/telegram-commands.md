# Telegram commands

In **Connections & budget → Connections**, save your BotFather bot token. Job Radar verifies the bot automatically, starts listening, and shows a one-click **Open Telegram and press Start** link (also available anytime from the Connections card or **Telegram** tab). The single-use link expires in ten minutes; pressing Start binds your private chat, sends a confirmation message, enables commands (`/run`, `/track`, `/cancel`, `/links`, `/history`, `/help`), and enables Telegram pipeline run notifications. You can adjust digest filters or pause Telegram digests anytime under **Notifications**. Changing a saved connection needs password confirmation after 15 minutes. You can also enable **Private bot commands** and enter manual IDs under Advanced. Start a private conversation with that bot. Your positive personal chat ID is also your Telegram user ID and controls command access by default. For group digests, keep the negative group chat ID as the destination and enter your own positive user ID as the private controller.

| Command | Result |
| --- | --- |
| `/run` | Queue collection → filtering/evaluation → private digest using your saved profile and budgets. |
| `/track` | Add an external application through position, company and optional-link prompts, then confirm the preview. |
| `/cancel` | Discard the open application draft. |
| `/links` | Buttons for your dashboard, run history, preferences and connections. |
| `/history` | Your last five runs, with status, available progress, spent/reserved cost and result links. |
| `/help` | List the commands and how they use your settings. |

`/start` also shows help. Commands work only in the authorized private conversation. They never grant access to another user's runs or bypass website sign-in. A bot shared by multiple accounts needs different controller IDs; ambiguous routing is disabled.

`/track` records an application you have submitted. Send `/skip` when the job link
is unavailable. The shortcut `/track Platform Engineer | Acme | https://example.com/job`
opens the same preview; the link is optional. Nothing is saved until you choose
**Save application**. **Change details** restarts entry; **Cancel** or `/cancel`
discards it. Drafts expire after 15 minutes and survive a listener restart.
The preview uses Applied and today's date in your account timezone; correct the date, stage
and other details on the website afterward. Creation requires no CV, search setup
or AI key and never starts a run. Duplicate links open the existing application
without changing progress. If a known source position has not been tracked yet,
the bot offers its existing position page so you can mark it applied there.

`/run` acknowledges with a link immediately after queueing. Only one run can be active for your account, and repeated starts have a one-minute cooldown. Run-started completion digests go to the requesting private conversation, even when normal automatic digests are disabled or addressed to a group. Persistent delivery settings stay unchanged. Match filters, deduplication, budgets and job limits still apply. Completed evaluation runs send a quiet completion message when nothing qualifies. Ordinary collection/evaluation failures also send a completion summary. A worker interruption remains visible in `/history` and the run page; paid work is never replayed automatically. Do not repeat `/run` solely because a reply is delayed: check `/history` first.

The listener starts with `job-radar serve` and runs during AI work in the separate worker. **Connections & budget** shows listening, missing configuration, conflicting account mappings, existing webhooks or another listener. Refresh the page after enabling. Old messages predating activation and messages older than five minutes are ignored. Only one deployment may poll a given token; leave commands disabled in other development/production stacks sharing it. Existing webhooks are preserved.

Offsets, run creation and reply intents are durable. Accepted commands are not replayed after restart. Uncertain command replies are not resent automatically; the run itself remains queued and visible in history. An outbound acknowledgement failure does not cancel work. Tokens remain encrypted and are never embedded in dashboard links.

Command and digest links use their services' matching deployment origin. Production links open the public authenticated dashboard. Development links require private access to that development stack; run IDs cannot be moved between their databases. See [Telegram digests](telegram-digests.md) and [decision 0014](0014-private-telegram-commands.md).
