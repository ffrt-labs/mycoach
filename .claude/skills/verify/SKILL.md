---
name: verify
description: Check that a MyCoach change works end to end with no real side effects. Boots the app in dev-safe on seeded data, exercises the changed pages, endpoints, jobs and emails, then runs make check and make e2e, and saves the evidence under .verify/. Use before a commit, a PR, or saying a change is done.
---
# Verify a MyCoach change

Dev-safe only. Never use the real `.env`, `mycoach.db*` or any credential, and never allow a network host for the app: with the sandbox's egress blocked, any outbound call shows up as a sandbox violation, and that is a failure.

Evidence goes in `.verify/<YYYYMMDD-HHMM>/` (gitignored). Set `V=.verify/$(date +%Y%m%d-%H%M)` and `mkdir -p $V`. In the Bash sandbox, also set `UV_CACHE_DIR=$TMPDIR/uvcache UV_OFFLINE=1`.

## 1. Start fresh
```bash
rm -rf dev-safe.db dev-safe.db-shm dev-safe.db-wal .outbox
make seed > $V/seed.log 2>&1
```

## 2. Boot, exercise, stop: in one Bash command
In the sandbox each command gets its own network, so a server started in one command can't be reached from the next.
```bash
make dev-safe > $V/app.log 2>&1 &
for i in $(seq 60); do curl -s -o /dev/null http://localhost:8000/api/system/status && break; sleep 0.5; done
curl -sS -o $V/generate.json -w '%{http_code}\n' -X POST http://localhost:8000/api/coaching/today/generate
curl -sS -o $V/dashboard.html -w '%{http_code}\n' http://localhost:8000/
# ...the pages and endpoints the change touches
pkill -f '[u]vicorn mycoach.main:app'
```
- Check each status code and that the expected text is in the saved body. Grep `$V/app.log` for `ERROR` and tracebacks.
- Pages, driven in a browser: copy the pattern in `e2e/app/` (Playwright, blocked off-site requests) rather than ad hoc scripts. Tailwind and htmx come from CDNs, so pages render unstyled offline.
- Garmin: `POST /api/sources/sync/garmin` syncs from the fake source.

## 3. Jobs and emails
- `make run-job JOB=<id>` for any job the change touches (garmin_sync, daily_briefing, post_workout_analysis, weekly_plan, weekly_recap). Exit 3 means skipped on purpose; read `skip_reason`. Emails it sends land in `.outbox/`.
- Email templates: `make render-emails`, then read `.outbox/<kind>--<state>.html` and `.outbox/gallery.html`.

## 4. Mechanical checks
```bash
make check > $V/check.log 2>&1; echo "exit=$?"
make e2e   > $V/e2e.log 2>&1;   echo "exit=$?"
```
`make check` takes about 5 minutes; locally the Postgres tests skip, CI runs them. In the Claude Bash sandbox the two `e2e/app/test_logger.py` sync tests error (loopback only, so Chromium stays offline). That's expected there: say so and cite CI's `make e2e` job instead.

## 5. Report
One line per criterion: met or not met, with the command, its exit code and the evidence path under `$V`. Anything you could not exercise is UNVERIFIED, with the reason.
