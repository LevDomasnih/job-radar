# Job Radar

Find software engineering jobs for a Germany-based Senior, Staff or Tech Lead candidate. Job Radar searches freehire, removes duplicates and keeps uncertain matches for review.

## Get started

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/). Run from the project directory:

```bash
uv sync --frozen
uv run job-radar ingest
uv run job-radar jobs --relevance relevant
uv run job-radar stats
uv run job-radar report
```

Searches and preferences live in [config/](config/). Results are stored locally in SQLite; no API key is required for personal, noncommercial reads.

See the [usage guide](docs/usage.md), [quality report](reports/ingestion-quality.md) or [documentation index](docs/index.md). Project guidance for coding agents is in [AGENTS.md](AGENTS.md).
