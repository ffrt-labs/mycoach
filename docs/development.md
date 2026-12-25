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
# make test runs the same suite in parallel (pytest-xdist, one worker per CPU; the
# Postgres tests share one worker). PYTEST_WORKERS=0 runs it in one process.
make test

# Include the *_postgres tests (CI runs them; they need a superuser on a scratch Postgres 16)
MYCOACH_TEST_PG_URL=postgresql+asyncpg://postgres@127.0.0.1:5432/postgres uv run pytest

# The logger PWA's tests (Node comes from the nodejs-wheel-binaries dev dependency)
make test-js

# Run a specific test file
uv run pytest tests/test_api/test_system.py

# Lint and format (`make lint`; CI runs `make check` with Postgres on every pull request)
uv run ruff format --check .
uv run ruff check src/ tests/ e2e/ conftest.py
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
- The Garmin sync reads a fake Garmin source (`mycoach.sources.garmin.fake`): no
  login, token store or network. Its synthetic data
  (`mycoach.sources.garmin.synthetic`) is the same for a given day every run, and
  goes through the real mappers. Garmin weigh-ins are never imported, so the sync
  brings no body measurements.
- Data lives in `./dev-safe.db`, never `mycoach.db`. Boot creates user 1 and its
  athlete if missing.

`make seed` gives `dev-safe.db` a synthetic athlete (`mycoach.tools.seed_dev`):
user 1 with a routine, a standing availability and 30 days of Garmin health,
Garmin swims and runs and Logger gym sessions, ending today. The Garmin data
comes from the same fake source as the dev-safe sync, and its week matches the
seeded availability (gym Monday and Thursday from the Logger, swim Tuesday, run
Wednesday and Saturday), so a sync afterwards adds no activities. The fake
provider then writes this week's and last week's plans, last week's recap and an
analysis of the latest gym session. The data is the same on every run, and a
second run adds nothing. It refuses to run unless `MYCOACH_ENV` is `dev-safe` or
`test`.

A seeded database has today's recovery data, so the dashboard's briefing button
(`POST /api/coaching/today/generate`) works. An unseeded one has none: that call
answers 422 and only `?force=true` gets a briefing.

Without seeding, sync synthetic Garmin data with
`curl -X POST 'localhost:8000/api/sources/sync/garmin?days=30'` (re-running it
changes nothing), then generate today's briefing with
`curl -X POST 'localhost:8000/api/coaching/today/generate'` and open the dashboard.

### Running a scheduler job

Dev-safe has no scheduler, so run a job by hand with `make run-job JOB=<id>`
(`MYCOACH_ENV=dev-safe python -m mycoach.tools.run_job <id> [--day YYYY-MM-DD]`).
The ids are `garmin_sync`, `daily_briefing`, `post_workout_analysis`,
`weekly_plan` and `weekly_recap`. The job runs in the foreground and records its
`job_runs` row as the scheduler would, then prints one JSON object: its status,
the skip reason or error, every run it recorded (a failed Garmin login also
records `garmin_auth_alert`), the coaching insights it wrote and the
`.outbox/` files it produced. `daily_briefing` runs one briefing attempt (sync,
then generate), not the time-of-day poll. `--day` is the athlete's local day,
today by default.

In dev-safe the jobs always build their emails and write them to `.outbox/`,
even with `MYCOACH_EMAIL_ENABLED` false (`Settings.emails_on`). The athlete's
own email preferences still apply. Outside dev-safe, email off still means no
email.

| Exit code | Meaning |
|-----------|---------|
| 0 | The job succeeded. |
| 1 | The job failed; `error` says why. |
| 2 | Bad arguments, or an unknown job id. |
| 3 | The job skipped on purpose; `skip_reason` says why (for example, the recap already exists). |
| 4 | Refused: `MYCOACH_ENV` is not `dev-safe`. Nothing ran and `.env` wasn't read. |

After `make seed`, `weekly_recap` skips (exit 3) because the seed already
recapped last week. To see a recap email, run it a week back:
`make run-job JOB=weekly_recap DAY=<a day last week>` recaps the week before.
Running a job twice usually skips the second time for the same reason.

`make` reports any non-zero code as its own `Error N` and exits 2, so call
`python -m mycoach.tools.run_job` directly when the exact code matters.

## Emails

The redesign mockups in `docs/superpowers/specs/assets/2026-11-19-email-redesign/`
are a record of the original design, not the spec (#295). An email is checked by
machine instead:

- **Fixtures** (`mycoach.email.fixtures`): one fixed input per email kind and state,
  rendered by the real `render_<kind>` in `email/sender.py`. `fixture(kind, state)`
  finds one, `FIXTURES` lists them. `make render-emails`
  (`python -m mycoach.tools.render_emails [--out DIR]`) writes them all to
  `.outbox/<kind>--<state>.html`, byte-identical between runs.
- **Content contract** (`src/mycoach/email/content_contract.toml`, checked by
  `mycoach.email.contract.check`): per kind, its sections in order, the ones each
  state must carry, and the Coach notes each section must show. Sections are named by
  the `name` argument of the `ui.hero`, `ui.section` and `ui.cta` macros
  (`data-section` in the HTML). A new section needs a name and a place in the
  contract.
- **Compatibility lint** (`mycoach.email.compat.lint`): fails CSS that a mainstream
  client doesn't support, from caniemail data vendored in
  `src/mycoach/email/caniemail_css.toml`. Offline: refresh it on purpose with
  `scripts/vendor_caniemail.py` and review the diff. CSS the data can't place fails
  until it is added to `compat.py`, and a gap used on purpose is listed there with what
  the client shows instead.
- **Design tokens** (`mycoach.email.design_tokens`, #306): no raw colour or font in a
  template.

- **Component gallery** (`mycoach.email.gallery`, `templates/gallery.html`, #308):
  every macro in `templates/components/` and every partial, rendered from the
  fixtures' views on one page with the emails' style sheet and dark mode. It replaces
  the static status-components mockup as the visual reference. `make render-emails`
  writes it to `.outbox/gallery.html`. A new component needs an entry
  (`tests/test_email/test_gallery.py` fails otherwise).

All of them run in `pytest` (`tests/test_email/test_content_contract.py`,
`test_compat_lint.py`, `test_render_emails.py`, `test_gallery.py`), so `make check`
and CI run them. `make lint-emails` runs the compatibility lint on its own; `make check` runs it
as part of `make test`.

### Screenshots

`make e2e` screenshots every fixture and the gallery in Chromium at 600 px (desktop)
and 344 px (the Gmail app on a phone), light and dark, and compares each with its
PNG in `e2e/visual/baselines/` (`e2e/visual/test_email_screenshots.py`). It needs
Playwright's Chromium once: `uv run playwright install --only-shell chromium`.

- **Threshold** (`e2e/visual/compare.py`): a pixel differs when a colour channel moved
  by more than 4/255; a screenshot fails when more than 50 pixels differ or its size
  changed. A failure writes `<shot>-before.png`, `-after.png` and `-diff.png` (changes
  in red) to `e2e/visual/artifacts/`; CI uploads them as `screenshot-diffs`.
- **Determinism** (`e2e/visual/browser.py`): no network (every request is blocked,
  and the Google Fonts stylesheet is answered with the IBM Plex files vendored in
  `e2e/visual/fonts/`), no system font for text (a test fails if one is used), device
  scale factor 1, no hinting or LCD text. The Chromium build is pinned by `playwright`
  in `uv.lock` and recorded in `e2e/visual/browser.txt`; another build fails the run.
- **Changing what an email looks like**: run `make e2e-update-baselines` and commit
  the new baselines with the template, component or token change. CI's baseline rule
  (`python -m mycoach.tools.check_baselines origin/main`) fails a PR whose baselines
  change without anything under `src/mycoach/email/` or `e2e/visual/` changing too.
- **Bumping Playwright** changes the browser: re-record the baselines in the same PR
  (`browser.txt` changes with them, which satisfies the rule).

## Browser tests of the pages and the logger

`make e2e` also drives the app itself in Chromium (`e2e/app/`). Once per run,
`e2e/app/serve.py` seeds a throwaway SQLite database with the dev athlete
(`seed_dev.seed()`) and serves the app in dev-safe on a free port of 127.0.0.1, with an
environment built from scratch (no `MYCOACH_*` or credential from the shell, and a blank
`MYCOACH_LOGGER_ORIGIN`, so the logger is served on the same origin).

- **Pages** (`test_pages.py`): the dashboard (including generating today's briefing),
  history, an insight, the plan, the routine and availability, each checked for what
  the seed put there.
- **Logger** (`test_logger.py`): the service worker installs and serves the shell
  offline; a session logged offline is queued, and syncs when the browser is back
  online, which the test checks through the app's API.
- **No network**: the browser reaches the app and nothing else. Every other request is
  aborted (the pages' CDN scripts and fonts among them, so the pages render unstyled)
  and Chromium resolves no host name.
- Chromium thinks a machine with only a loopback interface is offline and never goes
  back online, so the logger tests fail there with a message saying so (a sandbox
  without networking, say). CI runners and workstations are fine.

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

## Replaying the Vitals check

`python -m mycoach.tools.replay_vitals` replays the Vitals check rules (`coaching/vitals.py`)
over the saved Garmin history: which overnight readings the payloads hold, which mornings
would have asked "Feeling ill?", and how often outside a logged illness (#317). It only
reads: the database refuses writes in its transactions. Against production, where the app's
environment is loaded:

```bash
docker compose exec mycoach python -m mycoach.tools.replay_vitals
```

If a reading says "not found", pick its key from the printed list and pass it with
`--breathing-key` or `--skin-temp-key`. The output is personal health data: don't commit it.

## Tracing and evals

To check that every scheduled coaching run has a trace, run
`uv run python -m mycoach.tools.trace_coverage --days 30`. See [trace-coverage.md](trace-coverage.md).

To test a prompt change on a Langfuse dataset before promoting it, run
`uv run python -m mycoach.evals run --dataset <name> --label staging --limit N`, or a
prompt experiment in the Langfuse UI. See [evals.md](evals.md) for the
UI's LLM connection setup, the dataset item contract and dataset sizes.
