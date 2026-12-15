## Project Overview

MyCoach is an AI-powered personal fitness coaching app

## Commands

```bash
uv run pytest tests/test_api/test_system.py   # one test file
uv run python -m mycoach.tools.migrate        # apply both migration histories
make check      # ruff, mypy, pytest and the logger tests; the Stop gate and CI run it
make dev-safe   # boot with fakes on :8000: no .env, fake LLM, scheduler and Langfuse off, emails written to .outbox/
make render-emails  # every email kind and state from fixtures into .outbox/<kind>--<state>.html, plus the component gallery
make lint-emails    # the email-client CSS compatibility lint alone; make check runs it inside make test
make seed       # a synthetic dev athlete in dev-safe.db: about 30 days of data; rerun-safe
make run-job JOB=weekly_plan  # run one scheduler job in dev-safe; prints JSON, exit 0 ok, 1 failed, 3 skipped
make e2e        # browser suites: email screenshots vs e2e/visual/baselines/ (diffs in e2e/visual/artifacts/), and the pages and logger PWA against a seeded dev-safe app
make e2e-update-baselines  # re-record them with a template, component or token change; CI refuses baseline-only changes
```

More commands are in `docs/development.md`.

Before saying a change works, follow the verify recipe in `.claude/skills/verify/SKILL.md`: it boots dev-safe on seeded data, exercises the change and saves the evidence under `.verify/`.

## Personal data

The main checkout holds the athlete's real data and credentials: `.env`, `mycoach.db*`, `verify.db-*`, `garmin-api-data/`, `*.har` and `.garmin_tokens/`. Don't read, copy or symlink them. `.claude/settings.json` denies reading them only in a session started in the main checkout: its rules are relative to the session's working directory, so a session started in a worktree isn't kept away from the main checkout's files by them. Deny rules for those need absolute paths and belong in your user-level settings.

Never boot the app with the real `.env`. It has live Garmin and Hevy credentials and email turned on, so the scheduler would sync Garmin and send real emails. Boot with `make dev-safe` instead: it never reads `.env` and refuses to start if a real credential is in the environment. `.env.example` is safe to read.

## Methodology

Any change to what the coach tracks, a threshold it reads, a Coaching principle or a coach rule in a prompt follows `docs/METHODOLOGY.md`: cite the source and its evidence tier, record it in `docs/research/`, name the trigger, compute the number in code as a named constant, and ship prompt changes as a new version with golden files.

## Agent skills

### Issue tracker

Issues live in GitHub Issues (`ffrt-labs/mycoach`, uses the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context — `CONTEXT.md` at the repo root and ADRs in `docs/adr/`. See `docs/agents/domain.md`.
