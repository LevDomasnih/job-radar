# Job Radar

Open the invite-only [dashboard](https://jobs.valeriizhyla.com). Development runs separately; reviewed PRs merged into `main` deploy automatically. See [deployment](docs/deployment.md) for setup and recovery.

Find engineering opportunities, understand the fit and keep a personal shortlist. Job Radar combines freehire collection, configurable AI evaluation through OpenRouter and Telegram digests in a dashboard with separate user accounts.

## Get started

With Docker Compose, run from the project directory:

```bash
mkdir -p data
docker compose up --build -d
docker compose exec web job-radar create-user you@example.com --admin
```

Open [the dashboard](http://localhost:8805), sign in and configure your interests, rating weights and connections. Credentials are encrypted and private to your account. The dashboard binds to the server's loopback interface.

Enable [Telegram commands](docs/telegram-commands.md) to run pipelines and check recent results from your bot.

Use the [company library](docs/company-library.md) for reusable product facts, workplace metrics and optional research from company websites, Indeed, Comparably and Levels.fyi.

See [dashboard setup](docs/dashboard.md), [CLI usage](docs/usage.md) or [operations](docs/operations.md). Machine guidance: [AGENTS.md](AGENTS.md).

For a separate test account and OpenRouter/Telegram credentials from `.env`, see [development credentials](docs/development-credentials.md).
