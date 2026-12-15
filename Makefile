PORT ?= 8000
# Extra pytest flags, e.g. `make check PYTEST_ARGS="-x"`. CI adds its junit report here.
PYTEST_ARGS ?=
PYTEST_WORKERS ?= auto
# Node from the nodejs-wheel-binaries dev dependency, so no system Node is needed.
NODE ?= uv run python -m nodejs_wheel

# Is the change green? (#300) The verify-harness Stop gate runs this before a Claude
# session may end its turn, and CI runs the same target. Needs no .env and no credentials:
# conftest.py pins fake settings and a throwaway database. Exits non-zero if any check fails.
.PHONY: check lint typecheck test test-js
check: lint typecheck test test-js

lint:
	uv run ruff format --check .
	uv run ruff check src/ tests/ e2e/ conftest.py

typecheck:
	uv run mypy src/mycoach/

# In parallel, one pytest-xdist worker per CPU (PYTEST_WORKERS=0 runs it in one process).
# loadgroup keeps the Postgres tests on one worker: they share the cluster's roles.
test:
	uv run pytest -q -n $(PYTEST_WORKERS) --dist loadgroup $(PYTEST_ARGS)

test-js:
	$(NODE) --test src/mycoach/static/logger/app.test.js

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

# Run one scheduler job to completion in dev-safe (#305) and print its result as JSON:
# make run-job JOB=weekly_plan [DAY=2026-12-14]. Exit 0 success, 1 failed, 2 bad
# arguments or unknown job id, 3 skipped on purpose (reason printed), 4 not dev-safe.
.PHONY: run-job
run-job:
	MYCOACH_ENV=dev-safe uv run python -m mycoach.tools.run_job $(JOB) $(if $(DAY),--day $(DAY))

# Every email kind and state from its fixture, into .outbox/<kind>--<state>.html (#307),
# and the component gallery into .outbox/gallery.html (#308).
.PHONY: render-emails
render-emails:
	uv run python -m mycoach.tools.render_emails

# The email-client compatibility lint (#307): fails on CSS in any rendered email that a
# mainstream client doesn't support, offline, from the vendored caniemail data. This runs
# it on its own; make check already runs it inside `make test`, so it isn't a prerequisite.
.PHONY: lint-emails
lint-emails:
	uv run pytest -q tests/test_email/test_compat_lint.py

# The browser suites (#308): every email fixture and the component gallery screenshotted
# in Chromium at desktop and phone width, light and dark, against e2e/visual/baselines/.
# Offline: fonts are vendored and every other request is blocked. A failed screenshot
# leaves before/after/diff PNGs in e2e/visual/artifacts/. And (#309) the main pages and
# the logger PWA (offline shell, offline queue, sync on reconnect) against the app booted
# in dev-safe on a free port with a freshly seeded throwaway database; the browser reaches
# that app and nothing else. Not part of check: it needs
# Playwright's Chromium (`uv run playwright install --only-shell chromium` once).
.PHONY: e2e e2e-update-baselines
e2e:
	uv run pytest -q e2e/ $(PYTEST_ARGS)

# Re-record the screenshot baselines after an intended template, component or token
# change, and commit them with it: CI refuses baselines that change on their own.
e2e-update-baselines:
	MYCOACH_UPDATE_BASELINES=1 uv run pytest -q e2e/visual/ $(PYTEST_ARGS)
