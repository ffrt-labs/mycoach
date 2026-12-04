# Architecture

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Web Framework | FastAPI + Uvicorn |
| Database | SQLite (async via aiosqlite) + SQLAlchemy 2.0 + Alembic |
| Garmin Integration | `garminconnect` + `garth` |
| Gym Data | Hevy CSV import |
| LLM | OpenRouter pay-as-you-go API via the `openai` SDK, zero retention and no training on every request ([ADR 0004](docs/adr/0004-coaching-provider-must-not-train-on-health-context.md)); Claude Code CLI selectable by hand |
| Frontend | Jinja2 + HTMX + Tailwind CSS |
| Testing | pytest + pytest-asyncio + httpx |
| Quality | ruff (lint + format), mypy |
| Python | 3.11+ |

## Project Structure

```
src/mycoach/
  main.py             # FastAPI app factory with lifespan
  config.py           # Pydantic Settings (env-based config)
  database.py         # Async SQLAlchemy engine + session
  models/             # SQLAlchemy ORM models
  schemas/            # Pydantic DTOs
  sources/            # Data source plugin system
    base.py           #   Abstract DataSource interface
    garmin/           #   Garmin Connect integration
    hevy/             #   Hevy CSV import
  coaching/           # AI coaching engine
    engine.py         #   LLM call orchestration
    prompt_builder.py #   Context assembly for prompts
    response_parser.py#   JSON -> Pydantic validation
    sports/           #   Sport-specific logic
  api/
    routes/           #   REST API endpoints
    pages/            #   PWA page routes (Jinja2)
  prompts/            # Versioned prompt templates (v1/, v2/, ...)
  templates/          # Jinja2 HTML templates
  static/             # CSS, JS, PWA manifest
  email/              # Email sender + templates
  scheduler/          # APScheduler jobs
tests/                # pytest test suite
alembic/              # Database migrations
```

## Data Pipeline

MyCoach collects data from two sources, stores it in a normalized database, then assembles relevant subsets into LLM prompts for each coaching feature.

```
Garmin API / Hevy CSV → Mappers → DB Models → Context Queries → Serialization → Formatting → Prompt Template → LLM
```

### Data Sources

**Garmin Connect** (daily sync via `garminconnect`):

`garminconnect` logs in, keeps the session in `garmin_tokens.json` under `MYCOACH_GARMIN_TOKEN_DIR` (default `.garmin_tokens/`), and returns raw JSON dicts, which give us every API field (e.g. activity-linked Body Battery events, coaching feedback). `sources/garmin/client.py` wraps it.

- Docs (garminconnect): https://github.com/cyberjunky/python-garminconnect

```
GarminClient.connect()  (holds .login.lock in the token dir, so logins never overlap)
    ↓
Garmin().login(tokenstore=token_dir) → resumes the saved session, refreshing it near expiry
    ↓  Garmin refused the session (401, or the refresh token rejected)?
    ↓  → move it to garmin_tokens.json.rejected, log in once with email + password
    ↓
Garmin.get_body_battery(), get_stats(), etc. → raw JSON dicts
    ↓
mappers.py → extracts fields into DailyHealthSnapshot ORM model
```

When a login still fails, the reason (wrong password, rate limited, Garmin unreachable) is shown by the dashboard's sync button, recorded on the `garmin_sync` job run, and emailed once by the daily scheduled sync (`garmin_auth_alert` run).

| API Call | Metrics Collected |
|----------|-------------------|
| `get_stats()` | Resting HR, max HR, avg HR, steps, intensity minutes |
| `get_hrv_data()` | HRV status, 7-day HRV average |
| `get_sleep_data()` | Sleep duration, score, deep/light/REM/awake minutes |
| `get_body_battery()` | Body Battery high/low |
| `get_stress_data()` | Average stress level |
| `get_training_readiness()` | Training readiness score |
| `get_training_status()` | Training load, training status classification |
| `get_max_metrics()` | VO2 max |
| `get_respiration_data()` | Average respiration rate |
| `get_spo2_data()` | Average SpO2 |
| `get_activities_by_date()` | Activities with HR zones, training effects, duration, calories |

**Hevy CSV Export** (manual upload, free tier):

| CSV Column | Stored As |
|------------|-----------|
| `title`, `start_time`, `end_time` | Activity metadata |
| `exercise_title`, `set_index`, `set_type` | GymWorkoutDetail (one row per set) |
| `weight_lbs` / `weight_kg` | `weight_kg` (auto-converted) |
| `reps`, `rpe` | Per-set metrics |
| `distance_miles` / `distance_km` | `distance_meters` (auto-converted) |
| `duration_seconds` | Set duration |
| `superset_id`, `exercise_notes` | Grouping and annotations |

### Database Models

**DailyHealthSnapshot** — one record per day, 23 fields:
- Heart: `resting_hr`, `max_hr`, `avg_hr`, `hrv_last_night_ms`, `hrv_7day_avg`
- Sleep: `sleep_duration_minutes`, `sleep_score`, `sleep_deep_minutes`, `sleep_light_minutes`, `sleep_rem_minutes`, `sleep_awake_minutes`
- Recovery: `body_battery_high`, `body_battery_low`, `avg_stress`
- Training: `training_readiness`, `training_load`, `training_status`, `vo2_max`
- Other: `steps`, `respiration_avg`, `spo2_avg`, `intensity_minutes`
- Debug: `raw_data` (full JSON blob, never sent to LLM)

**Activity** — one record per workout, 12 fields:
- Metadata: `sport`, `title`, `start_time`, `end_time`, `duration_minutes`
- HR: `avg_hr`, `max_hr`
- Effort: `calories`, `training_effect_aerobic`, `training_effect_anaerobic`
- Detail: `hr_zones` (JSON), `data_source` (garmin/hevy/merged)

**GymWorkoutDetail** — one record per set, linked to Activity:
- `exercise_title`, `set_index`, `set_type` (normal/warmup/dropset/failure)
- `weight_kg`, `reps`, `rpe`, `distance_meters`, `duration_seconds`
- `superset_id`, `exercise_notes`

**WeeklyPlan / PlannedSession** — AI-generated training plans:
- Plan: `week_start`, `mesocycle_week`, `mesocycle_phase`, `summary`
- Session: `day_of_week`, `sport`, `title`, `duration_minutes`, `details`, `track`, `notes`, `completed`

**SportProfile** — per-sport configuration: `sport`, `skill_level`, `goals`, `preferences`, `benchmarks`

**WorkoutRoutine / RoutineDay / RoutineExercise** — gym routine templates:
- Routine: `name`, `is_active`
- Day: `name`, `day_of_week` (optional — when null, the engine dynamically assigns days via interleaving), `order_index`
- Exercise: `exercise_name`, `sets`, `rep_range`, `notes`

**MesocycleConfig** — per-sport periodization: `sport`, `phase` (build/peak/deload), `block_length_weeks`, `current_week`, `start_date`, `progression_rules`

**CardioGoal** — per-sport targets: `sport`, `weekly_target`, `fitness_goal`

> **SportProfile vs CardioGoal:** SportProfile is a broad capability/aptitude profile for all 4 sports (gym, swimming, padel, cardio) — storing skill level, preferences, and benchmarks that give the coaching LLM context about the user's ability. CardioGoal is a narrow, goal-focused target for cardio sports only (swimming, running) — storing concrete weekly training volume and fitness objectives. They are independent tables; a user can have both a swimming sport profile and a swimming cardio goal managing different aspects of coaching context.

### LLM-Powered Features Overview

5 features make LLM calls across 7 prompt types. All use v2 prompt templates, include 1 automatic retry on parse failure, and skip if already generated for the date/week (idempotency).

| Feature | Prompt Type(s) | Model | Trigger | Email |
|---------|---------------|-------|---------|-------|
| **Daily Briefing** | `daily_briefing` | Sonnet | Scheduled 6:30 AM + `POST /api/coaching/today/generate` | Yes |
| **Sleep Coaching** | `sleep` | Sonnet | Scheduled 6:30 AM + `POST /api/coaching/sleep/generate` | Yes |
| **Post-Workout Analysis** | `post_workout` | Sonnet | Manual: `POST /api/activities/{id}/analyze` | No |
| **Weekly Plan** | `gym_adjustment` (per gym day) + `cardio_plan` (all cardio slots) | Sonnet (gym) / Opus (cardio) | Scheduled Sunday 6 PM + `POST /api/plans/generate` | Yes |
| **Weekly Recap** | `weekly_recap` | Sonnet | Scheduled Monday 7 AM + `POST /api/coaching/weekly-recap/generate` | Yes |

**Weekly Plan** is a compound feature — it makes one `gym_adjustment` LLM call per gym day in the active routine, plus one `cardio_plan` call covering all remaining cardio slots.

#### Weekly Plan generation flow (`POST /api/plans/generate`)

The UI Regenerate button calls `POST /api/plans/generate?week_start=<YYYY-MM-DD>&force=true`. With `force=true`, the existing active plan is marked `"replaced"` instead of returning 409. The endpoint then:

1. Validates `week_start` is a Monday
2. Fetches shared context: availability slots, 7-day health trends, mesocycle context, active routine, cardio goals, sport profiles
3. Interleaves gym days across availability slots for optimal spacing (e.g. 5 slots + 2 gym days → Cardio, **Gym**, Cardio, **Gym**, Cardio), then assigns remaining slots to cardio
4. Creates a `WeeklyPlan` record and flushes to get an ID
5. **Gym track** — for each gym slot: fetches last week's per-exercise performance → calls LLM (`daily_model`, `GymAdjustmentResponse`) → saves `PlannedSession` with adjusted weights/RPE; falls back to raw routine on LLM failure
6. **Cardio track** — single call for all cardio slots: fetches last week's cardio performance → calls LLM (`weekly_model`, max 8192 tokens, `CardioPlanResponse`) → saves one `PlannedSession` per session; falls back to placeholder sessions on LLM failure
7. Each LLM call is traced in Langfuse, as a generation of the plan's trace
8. Finalizes plan with `summary` and `raw_llm_output`, commits, returns full plan with sessions

Total LLM calls per generation: **N + 1** (one per gym day + one for all cardio slots).

### What Each Feature Sends to the LLM

| Feature | Health Data | Activities | Plan/Routine | Profile | Time Window |
|---------|-------------|------------|--------------|---------|-------------|
| **Daily Briefing** | Today + 3-day trends (21 fields each) | Last 3 days | Today's planned sessions | Sport profiles | 3 days |
| **Weekly Plan** | 7-day trends | Last 14 days | Mesocycle context | — | 14 days |
| **Post-Workout** | Today's snapshot | Target activity (full detail + gym sets) + 5 similar | Matching planned session | — | Varies |
| **Sleep Coaching** | 14-day sleep trends (sleep + recovery fields) | Last 3 days | Tomorrow's planned session | — | 14 days |
| **Weekly Recap** | 7-day trends | Week's activities | Plan adherence + 4-week history + routine | — | 7 days + 4-week history |
| **Gym Adjustment** | 7-day trends | Last week's gym sets (per exercise) | Routine day exercises | Sport profiles + mesocycle | 7 days |
| **Cardio Plan** | 7-day trends | Last week's cardio activities | Cardio goals + availability | Sport profiles + mesocycle | 7 days |

**Health data formatting** — 21 of 23 DailyHealthSnapshot fields sent (excludes `raw_data` and internal IDs). Formatted with human-readable labels.

**Activity formatting** — Two modes:
- *List context* (daily briefing, recap, etc.): compact format with `title`, `sport`, `start_time`, `duration_minutes` only
- *Detail context* (post-workout): all 12 fields with labels + full gym set breakdown

**Prompt templates** are versioned in `prompts/v2/` to `prompts/v5/` (`BUNDLED_VERSIONS` in `prompt_builder.py` picks each operation's bundled set; `v5` is the structured-output contract, where the answer is Coach notes in typed slots). Each template receives pre-formatted markdown sections assembled by `prompt_builder.py`.

## Architecture Decisions

- **Hevy CSV over Hevy API** — CSV export is free; the API requires a Pro subscription
- **HTMX over React/Vue** — No separate frontend build; serves directly from FastAPI
- **SQLite for MVP** — Sufficient for single-user; SQLAlchemy ORM makes PostgreSQL migration a config change
- **APScheduler over Celery** — No broker needed for a few daily jobs in a single-user app
- **Dual LLM strategy** — Sonnet for cost-efficient daily tasks, Opus for high-quality weekly plan generation
- **Prompt versioning** — Langfuse holds the served prompts; the bundled templates in `prompts/v2/` to `v5/` are the fallback. Each insight and plan records the prompt version that produced it, and each call is traced in Langfuse
