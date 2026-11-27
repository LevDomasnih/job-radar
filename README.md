# Job Radar

Open the [dashboard](https://jobs.valeriizhyla.com). Sign up and wait for admin approval—we’ll email you when your account is ready. Bring your own OpenRouter key; Telegram is optional. Development runs separately; reviewed PRs merged into `main` deploy automatically. See [deployment](docs/deployment.md) for setup and recovery.

Find engineering opportunities, understand the fit and keep a personal shortlist. Job Radar combines freehire collection, configurable AI evaluation through OpenRouter and optional email/Telegram digests in a dashboard with separate user accounts.

## Get started

With Docker Compose, run from the project directory:

```bash
mkdir -p data
docker compose up --build -d
docker compose exec web job-radar create-user you@example.com --admin
```

Open [the dashboard](http://localhost:8805), sign in and configure your interests, rating weights and connections. Credentials are encrypted and private to your account. The dashboard binds to the server's loopback interface.

Choose editable search presets or let AI suggest queries from your profile. Preview and apply them, check your daily overview and browse full run history. See [your workspace](docs/personal-workspace.md).

Enable [Telegram commands](docs/telegram-commands.md) to run pipelines and check recent results from your bot.

Choose email, Telegram, both or neither in **Connections & budget → Notifications**. Results remain in the dashboard.

Track [applications](docs/applications.md) through screening, interviews and offers, record rejection or ghosting, and see your funnel.

Use [company notes](docs/company-library.md) to keep private plain-text notes across vacancies for the same employer, alongside per-position notes. Job Radar does not research companies on the web.

See [dashboard setup](docs/dashboard.md), [CLI usage](docs/usage.md), [operations](docs/operations.md) or [system health & alert setup](docs/observability-setup.md). Machine guidance: [AGENTS.md](AGENTS.md).

For a separate test account and OpenRouter/Telegram credentials from `.env`, see [development credentials](docs/development-credentials.md).

Set an optional [pipeline schedule](docs/scheduling.md) to run automatically every few hours or days.
