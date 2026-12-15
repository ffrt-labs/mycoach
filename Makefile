PORT ?= 8000
# Extra pytest flags, e.g. `make check PYTEST_ARGS="-x"`. CI adds its junit report here.
PYTEST_ARGS ?=
# Node from the nodejs-wheel-binaries dev dependency, so no system Node is needed.
NODE ?= uv run python -m nodejs_wheel

# Is the change green? (#300) The verify-harness Stop gate runs this before a Claude
# session may end its turn, and CI runs the same target. Needs no .env and no credentials:
# conftest.py pins fake settings and a throwaway database. Exits non-zero if any check fails.
.PHONY: check lint typecheck test test-js
check: lint typecheck test test-js

lint:
	uv run ruff format --check .
	uv run ruff check src/ tests/ conftest.py

typecheck:
	uv run mypy src/mycoach/

test:
	uv run pytest -q $(PYTEST_ARGS)

test-js:
	$(NODE) --test src/mycoach/static/logger/app.test.js

# Boot the app with fakes only (#301): never reads .env, refuses real credentials,
# coaches with the fake LLM provider, scheduler and Langfuse off, data in dev-safe.db.
.PHONY: dev-safe
dev-safe:
	MYCOACH_ENV=dev-safe uv run uvicorn mycoach.main:app --host 127.0.0.1 --port $(PORT)
