# Searches, overview and history

After completing your experience and target roles, open **Search setup → Suggest searches**. Set Location preferences and Search preferences first. Luna uses your OpenRouter key, search notes and AI budget to suggest complementary role groups. The server combines them with your location rules, up to ten queries in one active setup. Preview source counts and sample positions, inspect/copy the JSON or API requests, then **Apply suggestions** or **Edit queries**. Your active setup stays unchanged until you apply or save. Preview shows distinct sample positions and overlap between samples; actual collection records each query’s additional unique positions. Neither estimates market recall, and samples are not evaluated matches. Missing source previews retain the draft; changed profiles/searches require a fresh suggestion or manual editing. Generation is manual and sends no digest. See [0055](0055-explicit-discovery-preferences-and-split-notes.md).

**Search setup** offers backend, platform/reliability, frontend and data presets. Preview one or start from scratch, edit its fields, then **Save setup**. The account has one active setup, containing up to ten collection queries. Add/remove queries or switch one off; applying a private preset replaces the active setup. Pausing every query stops collection; existing jobs can still be evaluated. Existing opportunities remain; new runs use the saved plan. A queued run keeps the plan it was started with.

**My presets** is private to your account. **Save as preset** stores the edited plan without changing active searches. **Apply** makes a saved plan active. **Duplicate**, **Rename**, **Update preset** and **Delete** manage up to 50 plans; deleting one leaves active searches intact. Changes never start a pipeline.

Choose a country, several countries, cities, one region or anywhere for each search. Only the selected location filter is sent. Seniority and work-mode checkboxes are optional; none selected means any. Categories in Advanced use source facet slugs such as `backend`, `frontend`, `data_engineering`, `software_engineering`, `devops` or `sre`. Unsupported facets fail visibly. Queries support up to five uppercase `OR` alternatives, quotes and source query syntax. Collection age/quantity stay under **Connections & budget → Job queue**.

Searches collect; **Your profile**, other preference pages and **Ranking weights** and **Evaluation criteria** judge the result. Customize the engineering-scope criterion when targeting another discipline or level. Presets never rewrite your profile/rubric. Existing accounts keep their original engineering searches until saving a personal plan; new signups start with editable backend searches. Rule-only screening cannot confirm a custom scope. Saving a personal plan for the first time changes that rules baseline; later query changes preserve AI caches.

**Overview** shows new matching opportunities, Want to apply, active applications, due follow-ups, schedule state, spending and recent runs. New means untouched status, not unread. Follow-ups use the existing application calendar and remain manual. Run dates/history use UTC. Click the brand to return here; Opportunity inbox stays separate.

**Runs & delivery** has Recent activity, Runs, Email, Telegram and AI usage tabs. Browse every page, filter by UTC date and applicable status, and filter runs by task. Every delivery/usage row links to its run. The latest activity view is a compact sample, not a retention limit. Charges and uncertain reservations remain distinguishable in Overview and the underlying usage ledger.

## Pipeline safeguards

Each run refreshes newest postings and advances bounded backfill through older results. **Run results → Discovery coverage** shows new, updated and duplicate counts, capped searches and the next backfill offset. The source's changing offset pagination cannot guarantee exhaustive coverage.

Unconfirmed AI charges block retries for that vacancy/stage and unchanged evaluation inputs. Open the vacancy and explicitly acknowledge another charge to **Retry evaluation**; earlier reservations stay counted. Known-charge failures wait 24 hours before another automatic attempt, with a three-attempt automatic limit. Completed Jev screening is reused. Source requests time out after 60 seconds, AI requests after 90 seconds, and new processing stops after 15 minutes; completed work is retained. Notifications may finish afterwards.

## Account recovery and removal

Use **Forgot password?** on sign-in. An active, approved account with a verified email and password receives a one-use link lasting 30 minutes. Follow it, enter the new password twice, then sign in again. Resetting signs out all devices. Google-only users recover access through Google. No recovery flow grants administrator approval. Missing/disabled/unverified accounts receive the same public confirmation, without a usable reset email.

Email delivery uses the operator's existing SMTP configuration. Explicit recovery is still available after automatic mail is unsubscribed; the recovery email also contains the visible unsubscribe action. If mail is unavailable, an operator can still run `reset-password`. There are no new environment credentials.

**Account → Delete my account and private data** offers an export link, email confirmation and recent-sign-in check. Access and schedules stop immediately. The worker waits for in-flight work/mail to finish, then removes the account, keys and private records from the live database. Other users and shared public vacancies stay intact. The last administrator must provision another active administrator before deletion. Operator-managed historical snapshots are not erased by this flow.
