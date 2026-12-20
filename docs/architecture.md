# Architecture

How MyCoach is built: the stack, the code layout, how data gets in, and how a coaching run turns it into advice. For the domain vocabulary see [CONTEXT.md](../CONTEXT.md). For *why* the coach reads the data the way it does, see [METHODOLOGY.md](METHODOLOGY.md).

## Tech stack

| Layer | Technology |
|-------|-----------|
| Web framework | FastAPI + Uvicorn |
| Database | Postgres in production: one instance with a `health` and a `coaching` schema ([ADR 0001](adr/0001-single-postgres-instance-two-schemas.md)). SQLite for local development. SQLAlchemy 2.0 (async) + Alembic, one migration tree per schema (`alembic/`, `alembic_health/`) |
| Garmin integration | [`garminconnect`](https://github.com/cyberjunky/python-garminconnect) |
| Gym data | The built-in Logger, an offline-first PWA (`/logger`) |
| LLM | OpenRouter pay-as-you-go API via the `openai` SDK, with zero retention and no training on every request ([ADR 0004](adr/0004-coaching-provider-must-not-train-on-health-context.md)). The Claude Code CLI is selectable by hand |
| Prompts and tracing | Langfuse: source of truth for prompts, one trace per Coaching run ([ADR 0003](adr/0003-langfuse-source-of-truth-for-coaching-prompts.md)) |
| Analytics | Grafana over read-only, additive-only Analytics views in Postgres |
| Frontend | Jinja2 + HTMX + Tailwind CSS |
| Email | Resend or SMTP |
| Scheduling | APScheduler, in-process |
| Testing and quality | pytest + pytest-asyncio + httpx, ruff, mypy |
| Python | 3.11+ |

## Project structure

```
src/mycoach/
  main.py              # FastAPI app factory with lifespan
  config.py            # Pydantic Settings (env-based config)
  database.py          # Async SQLAlchemy engines + sessions
  health/              # The health side: owns Observed health facts behind the Health-data API
  sources/             # Ingestion: Garmin Connect, Logger imports, reconciliation into Canonical activities
    garmin/            #   Garmin client, mappers, weigh-in push
  coaching/            # The coaching side: context, derived summaries, LLM orchestration
    engine.py          #   Coaching runs (briefing, plan, post-workout, recap)
    prompt_builder.py  #   Coaching context -> prompt variables; bundled prompt versions
    providers/         #   OpenRouter and Claude Code LLM providers
    hrv.py, zone2.py, steps.py, vo2max.py, resting_hr.py, sleep_regularity.py, body.py, strength.py
                       #   Derived summaries: code computes every number the coach reads
    substitution.py, life_context.py
                       #   Completion rules: Substitution, Excused sessions, Ramp-back
  prompts/             # Bundled prompt templates (v2/ … v8/) and Coaching principles (principles/)
  models/              # SQLAlchemy ORM models (health and coaching schemas)
  schemas/             # Pydantic DTOs
  api/routes/          # JSON API
  api/pages/           # PWA pages (Jinja2)
  templates/, static/  # HTML templates, CSS/JS, the Logger PWA
  email/               # Email rendering and delivery
  scheduler/           # APScheduler jobs
  observability/       # Langfuse tracing, scores, Adherence scores
  evals/               # Prompt experiment harness (docs/evals.md)
  tools/               # Migrations, DB bootstrap, trace coverage, Langfuse prompt seeding
tests/                 # pytest suite, including golden prompt files
alembic/, alembic_health/   # Migrations for the coaching and health schemas
```

## Data in

```
Garmin Connect ─┐
                ├─► Source records ─► reconciliation ─► Observed athlete record ─► Health-data API ─► coaching
Logger (PWA) ───┘                    (Canonical activities,       (health schema)
Body page ───────────────────────►    Performed sets)
```

A **Source record** is an immutable copy of what a source sent. The health side reconciles source records into one **Canonical activity** per session. A Garmin activity and a Logger session of the same workout become one activity, carrying the Logger's **Performed sets**. Coaching code only reads through the **Health-data API**. It never queries health tables directly. See [CONTEXT.md](../CONTEXT.md) for the full vocabulary.

### Garmin Connect

A daily sync (`garmin_sync`, default 06:00) pulls the last 7 days. `garminconnect` logs in, keeps the session in `garmin_tokens.json` under `MYCOACH_GARMIN_TOKEN_DIR` (default `.garmin_tokens/`), and returns raw JSON dicts. `sources/garmin/client.py` wraps it.

```
GarminClient.connect()  (holds .login.lock in the token dir, so logins never overlap)
    ↓
Garmin().login(tokenstore=token_dir) → resumes the saved session, refreshing it near expiry
    ↓  Garmin refused the session (401, or the refresh token rejected)?
    ↓  → move it to garmin_tokens.json.rejected, log in once with email + password
    ↓
Garmin.get_stats(), get_hrv_data(), … → raw JSON dicts
    ↓
mappers.py → DailyHealthSnapshot and activity source records
```

When a login still fails, the reason (wrong password, rate limited, Garmin unreachable) shows up in three places: the dashboard's sync button, the `garmin_sync` job run, and one email from the daily scheduled sync (`garmin_auth_alert` run).

| API call | Metrics collected |
|----------|-------------------|
| `get_stats()` | Resting HR, max HR, avg HR, steps, intensity minutes |
| `get_hrv_data()` | Last night's HRV, 7-day average, HRV status, personal baseline band |
| `get_sleep_data()` | Sleep duration, score, deep/light/REM/awake minutes, sleep start and end |
| `get_body_battery()` | Body Battery high/low/morning |
| `get_stress_data()` | Average stress level |
| `get_training_readiness()` | Training readiness score, recovery time |
| `get_training_status()` | Training load, load focus, training status |
| `get_max_metrics()` | VO2 max |
| `get_respiration_data()` | Average respiration rate |
| `get_spo2_data()` | Average SpO2 |
| `get_activities_by_date()` | Activities with HR zones, training effects, duration, calories |

Weight entered on the Body page is pushed **to** Garmin Connect, one way. Garmin weigh-ins are never imported back.

### Logger

The Logger is an offline-first PWA for the gym floor (`/logger`, or its own origin, see [deployment.md](deployment.md)). It fetches the week's prescriptions from MyCoach and keeps sessions in IndexedDB until it's back online. Then it pushes them to `POST /api/sources/import/workouts`. Each finished session becomes a source record. Its sets become Performed sets on the reconciled Canonical activity.

### Body page

Body measurements (weight, waist) and Strength tests (grip, dead hang, farmer's carry) are entered by hand. They are Observed health facts with no source record behind them.

## Coaching runs

Each run is one LLM operation, or a group of them, over a **Coaching context** that coaching code builds from Health-data API queries. Before any prompt is assembled, the derived summaries (HRV against its baseline band, 7-day resting HR, sleep regularity, steps, weekly Zone 2, the VO2max trend, body trends, Strength tests) are **computed by code**. The prompt and the email get the same numbers. The LLM writes only Coach notes that interpret them. Every operation's system message ends with the [Coaching principles](../src/mycoach/prompts/principles/v2.md). See [METHODOLOGY.md](METHODOLOGY.md).

| Run | Operation(s) | Model tier | Schedule (default) | Manual trigger |
|-----|--------------|-----------|--------------------|----------------|
| **Daily briefing** | `daily_briefing` | daily | Every 15 min from 09:30, generating once the night's recovery data has synced (no generation after 14:00) | `POST /api/coaching/today/generate` |
| **Post-workout analysis** | `post_workout` | daily | When an activity settles (`CanonicalActivitySettled`), plus a 07:00 catch-up over the last 2 days | `POST /api/activities/{id}/analyze` |
| **Weekly plan** | `gym_adjustment` per gym slot + one `cardio_plan` | daily (gym) / weekly (cardio) | Sunday 18:00 | `POST /api/plans/generate` |
| **Weekly recap** | `weekly_recap` | daily | Monday 07:00 | `POST /api/coaching/weekly-recap/generate` |

The tiers map to `MYCOACH_OPENROUTER_MODEL_DAILY` and `MYCOACH_OPENROUTER_MODEL_WEEKLY`. Each run retries once on a parse failure, telling the model the validation error; on that retry, a prose slot that still runs up to 1.5× past its length limit is trimmed at a word boundary instead of failing the answer (labels and prescriptions are never trimmed). Each run is idempotent per day or week, unless it's forced. Every run is one Langfuse trace, with one generation per LLM attempt and Code check scores (`parse_ok`, `needed_retry`, `truncated`, `fallback_used`, `notes_fallback`).

### Weekly plan

`POST /api/plans/generate?week_start=<Monday>&force=true` (the UI's Regenerate button) replaces an existing active plan. Without `force` the call returns 409. The run:

1. Gathers the shared context: the week's availability slots, 7-day health trends, mesocycle position, the active routine, sport profiles, the previous week's training log and any Life context episodes in the week.
2. **Gym track.** For each gym slot, one `gym_adjustment` call adjusts the routine day's weights and RPE from last week's performance. If the call fails, the slot falls back to the unadjusted routine (scored `fallback_used`).
3. **Cardio track.** One `cardio_plan` call designs every remaining slot, giving each a Session intent (`aerobic_base`, `threshold`, `intervals`, `recovery`, `skill`).
4. Saves the `WeeklyPlan` and its `PlannedSession`s.

Total calls: **N + 1** (N gym slots, one cardio call). Without a routine, the plan is all cardio.

### Completion

A Planned session is done when a qualifying activity of its sport happened anywhere in its Mon–Sun week ([ADR 0005](adr/0005-completion-is-measured-per-week.md)). An unplanned activity that delivered the session's intent counts as a **Substitution**. Illness and travel (Life context episodes) can excuse sessions or relax the rules. The thresholds are named constants in `coaching/substitution.py` and `coaching/life_context.py`, and the definitions are in [CONTEXT.md](../CONTEXT.md).

### Prompts

Langfuse holds the served prompts. The bundled templates in `src/mycoach/prompts/` are the fallback and the seed (ADR 0003). `BUNDLED_VERSIONS` in `prompt_builder.py` picks each operation's set: `v4` by default, `v5` for operations on the Coach notes contract (typed, length-limited slots), and `v8` for the daily briefing. Each insight and plan records the prompt version that produced it. Any template change ships as a new version with golden files in `tests/test_coaching/golden_prompts/`.

## Decisions

The architecture decision records are in [`docs/adr/`](adr/):

- [0001](adr/0001-single-postgres-instance-two-schemas.md): one Postgres instance, two schemas, not two databases
- [0002](adr/0002-in-process-events-vocabulary-now-transport-later.md): durable events modelled as vocabulary now, transport later
- [0003](adr/0003-langfuse-source-of-truth-for-coaching-prompts.md): Langfuse is the source of truth for coaching prompts, and optional at runtime
- [0004](adr/0004-coaching-provider-must-not-train-on-health-context.md): the coaching LLM provider must not train on health context
- [0005](adr/0005-completion-is-measured-per-week.md): Completion is measured per Mon–Sun week

Smaller choices without an ADR:

- **HTMX over React/Vue.** No separate frontend build. Pages are served straight from FastAPI.
- **APScheduler over Celery.** No broker is needed for a handful of daily jobs in a single-user app.
