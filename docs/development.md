# Development

## Commands

```bash
# Run all tests
uv run pytest

# Run a specific test file
uv run pytest tests/test_api/test_system.py

# Lint and format (CI runs these three on every pull request)
uv run ruff format --check .
uv run ruff check src/ tests/
uv run mypy src/mycoach/

# Apply formatting
uv run ruff format .

# Create a new database migration
uv run alembic revision --autogenerate -m "description"
```

## Scripts

### Fetch raw Garmin data

`scripts/fetch_garmin.py` lets you manually fetch the raw response from each Garmin API endpoint. Useful for debugging, inspecting data shape, or verifying that a metric is available for a given date.

```bash
# Fetch all endpoints for today
uv run python scripts/fetch_garmin.py

# Fetch for a specific date
uv run python scripts/fetch_garmin.py --date 2026-02-20

# Fetch only specific endpoints
uv run python scripts/fetch_garmin.py --only sleep hrv stats

# Fetch activities over a date range
uv run python scripts/fetch_garmin.py --date 2026-02-01 --end-date 2026-02-26 --only activities

# Save raw JSON output to a file
uv run python scripts/fetch_garmin.py --date 2026-02-20 --out garmin_raw.json
```

Available endpoints: `stats`, `heart_rates`, `hrv`, `sleep`, `stress`, `body_battery`, `training_readiness`, `training_status`, `max_metrics`, `respiration`, `spo2`, `activities`.

Requires saved Garmin tokens in `.garmin_tokens/` (created automatically on first app run).

## Tracing and evals

To check that every scheduled coaching run has a trace, run
`python -m mycoach.tools.trace_coverage --days 30`. See [docs/trace-coverage.md](docs/trace-coverage.md).

To test a prompt change on a Langfuse dataset before promoting it, run
`python -m mycoach.evals run --dataset <name> --label staging --limit N`, or a
prompt experiment in the Langfuse UI. See [docs/evals.md](docs/evals.md) for the
UI's LLM connection setup, the dataset item contract and dataset sizes.
