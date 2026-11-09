# Development account and AI credentials

Use a dedicated provider key for development. Normal users still configure their own encrypted credentials through Connections & budget; there is no shared fallback credential.

## Configure the ignored .env

Copy `.env.example` to `.env` if absent, then edit the development section. Never commit the real file. The development helper enforces file mode 0600. Single-quote values containing spaces or `#`; `$` and `${...}` are literal because bootstrap interpolation is disabled.

```dotenv
JOB_RADAR_DEV_BOOTSTRAP=true
TEST_USER_EMAIL=dev@example.test
TEST_USER_PASSWORD='choose-a-unique-development-password'
TEST_OPENROUTER_API_KEY='your-development-key'
TEST_SCREENING=jev
TEST_JEV_MODEL=typesafe/jev-1.14
TEST_LLM_MODEL=openai/gpt-6-luna
TEST_SUMMARIES=true
TEST_RUN_BUDGET=0.10
TEST_MONTHLY_BUDGET=1
TEST_MAX_JOBS=5
TEST_TELEGRAM_BOT_TOKEN=
TEST_TELEGRAM_CHAT_ID=
```

These examples are placeholders, not installed credentials. The checked-in example disables bootstrap and has no password or tokens. OpenRouter is the only AI credential. `TEST_FREEHIRE_API_TOKEN` is optional source authentication; public vacancy reads need no key. A Telegram token/chat ID is stored but does not automatically enable delivery.

From a development branch:

```bash
sudo ./scripts/develop.sh                 # build, provision if enabled, start
sudo ./scripts/develop.sh bootstrap       # explicitly resync .env later
sudo ./scripts/develop.sh stop            # retains development data
```

Use `sudo env JOB_RADAR_DEV_PORT=8807 ./scripts/develop.sh` when another branch uses the default loopback port 8806. Access it through existing private access or an SSH tunnel. An alternate private file can be selected with `JOB_RADAR_DEV_ENV_FILE=/absolute/path/to/file`; production environment files are never sourced as shell code.

The bootstrap container has **no network**, mounts the file read-only, and exits before the normal development services start. It receives no credentials in Docker environment variables or command arguments. The persistent DB/key are separate from production. Tokens are copied into the managed test account's encrypted secret store; web and worker use that store as normal.

Bootstrap owns exactly one test account per development database. Initial creation makes it a development administrator. Later runs update only that managed identity and explicitly provided settings/credentials. A normal existing account cannot be adopted or overwritten. Blank tokens preserve saved values; remove credentials in the dashboard when needed. Changing the email/password revokes only the test account's sessions. Unchanged password/ciphertext remain unchanged. Active or cancelling runs, disabled accounts, missing encryption keys and unsafe environments fail closed.

Starting development never makes a paid AI call or sends a message. Use a deliberate manual run for a live pilot. Keep regular tests mocked. Set `JOB_RADAR_DEV_BOOTSTRAP=false` to stop importing settings on future starts; this retains the existing test account/data. Product interests, weights, notes and criteria edited in the dashboard are retained; explicit environment provider/model/budget/chat settings are reapplied on bootstrap.

## Direct CLI development

The normal CLI still does not load `.env` automatically. Provisioning is explicit and requires private development mode plus DB/key paths under `.development`:

```bash
JOB_RADAR_ENV=development uv run job-radar \
  --db .development/manual/job-radar.sqlite3 \
  --master-key-file .development/manual/master.key \
  bootstrap-test-user --env-file .env
```

Run serve/worker with the same DB/key arguments afterward. Public origin/Secure-cookie settings must not be enabled for this bootstrap. The production Compose files do not contain the bootstrap service or mount its credential file.

## Provider and model choices

[OpenRouter's TypeSafe SDK documentation](https://openrouter.ai/docs/guides/community/typesafe-sdk) documents Jev's System One endpoint with an OpenRouter bearer key. The same account/key can use its chat endpoint for supported LLMs. Jev supplies preliminary typed screening/ratings. The text stage verifies the supplied source, corrects mistaken screening findings, and writes the final structured assessment and brief.

Start with Jev 1.14 and GPT-6 Luna. [Official OpenAI documentation](https://developers.openai.com/api/docs/models/gpt-6-luna) describes Luna as intended for focused, high-volume tasks. The dashboard also offers DeepSeek V4 Flash 0731 and Qwen3.8 Flash. GLM 5.3 Flash is preserved for existing configurations but disabled for new UI selections: both its default and a constrained provider route returned HTTP 400 during the live pilot. Revalidate compatibility before enabling it. This is an initial selection, not a measured quality winner.

Choose the screening strategy (`rules`, `jev` or `llm`) and text model in the dashboard. No AI provider selection is needed. Model choices and price ceilings live in `platform/providers.py`, reviewed against the [OpenRouter catalog](https://openrouter.ai/api/v1/models?output_modalities=all) on 2026-11-08. Versions are explicit rather than `latest`/automatic model routing. Text calls require schema support, disable provider fallbacks and apply maximum per-token prices plus zero per-request fees. Unsupported/overpriced routes fail rather than silently switching to a different model. Jev uses the separate documented System One endpoint and its estimated input rate.

Reserve estimated cost before every request. OpenRouter-reported usage cost settles the ledger when available; otherwise known token counts use conservative ceiling rates. Unknown/ambiguous usage retains a reservation. Reasoning tokens are included in reported completion counts. Application allowances are estimates, not provider-enforced total spending caps; provider billing remains authoritative. Use separate provider/key limits where available. No automatic paid retries are made. The initial authorized live pilot is recorded in [pilot evidence](../reports/ai-pilot-2026-11-09.md); availability and quality still require revalidation for new routes or broader use.

## Upgrading from multiple AI providers

Migration 003 removes the retired provider/model settings and maps the old `gemini` screening mode to `llm` in current preferences and queued work. Existing model choices, criteria, weights and budgets are retained. Completed run/configuration history, assessments, notes, accounts and encrypted secret rows are preserved. Retired direct-provider tokens are inaccessible through credential routes and never used as an OpenRouter fallback. Users need their own OpenRouter key before making AI calls.

Evaluator version 2 marks old assessments stale. They remain visible in history; upgrades and bootstrap do not automatically reevaluate them or create paid work. `.env` no longer accepts `TEST_JEV_API_KEY`, `TEST_GEMINI_API_KEY` or `TEST_AI_PROVIDER`; remove those obsolete entries. An old `TEST_SCREENING=gemini` should be changed to `TEST_SCREENING=llm`.

The two stages have independent cache keys. Text-model comparisons reuse unchanged Jev screening; source, criterion, profile or employer-evidence changes invalidate it. Review both preliminary and final records in assessment history. Only evidenced unmet requirements meeting the configured rejection-confidence threshold skip text verification; automatic exclusion remains separately opt-in. See [pilot evidence](../reports/ai-pilot-2026-11-09.md).

For a direct Telegram digest, start the bot and set `TEST_TELEGRAM_CHAT_ID` to your personal chat ID. The ID returned by `getMe` belongs to the bot and cannot receive your digest. The initial pilot caught this configuration error; delivery remains pending until a personal destination is supplied.
