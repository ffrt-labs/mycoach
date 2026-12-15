# Development

## Commands

```bash
# Is the change green? ruff, mypy, pytest and the logger tests, the same steps CI runs.
# The verify-harness Stop gate runs it before a Claude session may end its turn.
make check

# Run all tests (no .env needed: conftest.py pins fake settings and ignores any .env).
# The email phone-render tests need Playwright's Chromium, installed once:
uv run playwright install --only-shell chromium
uv run pytest

# Include the *_postgres tests (CI runs them; they need a superuser on a scratch Postgres 16)
MYCOACH_TEST_PG_URL=postgresql+asyncpg://postgres@127.0.0.1:5432/postgres uv run pytest

# The logger PWA's tests (Node comes from the nodejs-wheel-binaries dev dependency)
make test-js

# Run a specific test file
uv run pytest tests/test_api/test_system.py

# Lint and format (`make lint`; CI runs `make check` with Postgres on every pull request)
uv run ruff format --check .
uv run ruff check src/ tests/ conftest.py
uv run mypy src/mycoach/

# Apply formatting
uv run ruff format .

# Apply both migration histories (coaching + health, in the required order)
uv run python -m mycoach.tools.migrate

# Create a new migration: coaching schema, or health schema
uv run alembic revision --autogenerate -m "description"
uv run alembic -c alembic_health.ini revision --autogenerate -m "description"
```

The suite never opens `./mycoach.db`: conftest.py points the app at a throwaway database,
and a run that creates or changes `mycoach.db*` in the working directory fails. It also
refuses to start when the temp directory has under 200 MB free
(`MYCOACH_TEST_MIN_FREE_MB`): a full temp volume shows up as random setup errors.

Any change to a prompt template or the Coaching principles ships as a new bundled
version with updated golden files in `tests/test_coaching/golden_prompts/` (ADR 0003).
A change to what the coach tracks, or to a threshold it reads, also follows the
checklist in [METHODOLOGY.md](METHODOLOGY.md#adding-or-changing-a-rule).

## Dev-safe mode

`make dev-safe` boots the app on http://127.0.0.1:8000 with fakes only, from a
fresh worktree with no `.env` (`MYCOACH_ENV=dev-safe`):

- `.env` is never read, so its real credentials can't reach the app.
- Boot fails, naming the variable, if a real credential is set in the
  environment: Garmin, OpenRouter, the Claude Code token, Langfuse, or an email
  transport (Resend or SMTP).
- Coaching uses the `fake` LLM provider, which answers each operation with a
  canned reply from `src/mycoach/coaching/providers/fake_replies/`.
- The scheduler doesn't start and Langfuse is off.
- Data lives in `./dev-safe.db`, never `mycoach.db`. Boot creates user 1 if missing.

An empty database has no recovery data, so generate today's briefing with
`curl -X POST 'localhost:8000/api/coaching/today/generate?force=true'`, then open
the dashboard.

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
`uv run python -m mycoach.tools.trace_coverage --days 30`. See [trace-coverage.md](trace-coverage.md).

To test a prompt change on a Langfuse dataset before promoting it, run
`uv run python -m mycoach.evals run --dataset <name> --label staging --limit N`, or a
prompt experiment in the Langfuse UI. See [evals.md](evals.md) for the
UI's LLM connection setup, the dataset item contract and dataset sizes.
