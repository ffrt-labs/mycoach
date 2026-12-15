PORT ?= 8000

# Boot the app with fakes only (#301): never reads .env, refuses real credentials,
# coaches with the fake LLM provider, scheduler and Langfuse off, data in dev-safe.db.
.PHONY: dev-safe
dev-safe:
	MYCOACH_ENV=dev-safe uv run uvicorn mycoach.main:app --host 127.0.0.1 --port $(PORT)

# Give dev-safe.db a synthetic athlete (#304): user 1, a routine, availability and about
# 30 days of health, activities and gym sessions, coached once by the fake provider.
# Running it again adds nothing; it refuses outside dev-safe and test.
.PHONY: seed
seed:
	MYCOACH_ENV=dev-safe uv run python -m mycoach.tools.seed_dev

# What CI runs (.github/workflows/quality.yml). pytest includes the email content
# contract and the email-client compatibility lint (#307).
.PHONY: check
check:
	uv run ruff format --check .
	uv run ruff check src/ tests/ conftest.py
	uv run mypy src/mycoach/
	uv run pytest
	node --test src/mycoach/static/logger/app.test.js

# Every email kind and state from its fixture, into .outbox/<kind>--<state>.html (#307).
.PHONY: render-emails
render-emails:
	uv run python -m mycoach.tools.render_emails
