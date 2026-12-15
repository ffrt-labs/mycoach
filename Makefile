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

# Run one scheduler job to completion in dev-safe (#305) and print its result as JSON:
# make run-job JOB=weekly_plan [DAY=2026-12-14]. Exit 0 success, 1 failed, 2 bad
# arguments or unknown job id, 3 skipped on purpose (reason printed), 4 not dev-safe.
.PHONY: run-job
run-job:
	MYCOACH_ENV=dev-safe uv run python -m mycoach.tools.run_job $(JOB) $(if $(DAY),--day $(DAY))
