# MyCoach

AI-powered personal fitness coaching app. Ingests data from Garmin (biometrics, activities) and Hevy CSV exports (gym workouts), analyzes it with the Claude API, and delivers personalized training plans and coaching feedback via a PWA and email.

Built for a single technically-proficient user training across multiple sports (gym, swimming, padel).

## Features

- **Multi-source data ingestion** — Garmin Connect for health metrics (HRV, sleep, Body Battery, training readiness, VO2 max) and activities (swimming, padel); Hevy CSV for detailed gym data (exercises, weights, reps, RPE)
- **Weekly workout plans** — AI-generated training plans across gym, swimming, and padel based on availability, biometrics, performance history, and mesocycle position. Gym and cardio days are automatically interleaved for optimal recovery spacing
- **Daily coaching feedback** — Morning briefing with sleep assessment, recovery status, training readiness verdict, and workout adjustments
- **Post-workout analysis** — Actual vs. planned comparison, HR zone analysis, training effect, and recommendations
- **Progressive programming** — Mesocycle tracking (4-6 week blocks), auto-progression, and fatigue management
- **Mesocycle management** — Configure periodized training blocks (build/peak/deload phases) per sport, with week tracking and progression rules that guide the AI's programming decisions
- **PWA interface** — Mobile-first dashboard with HTMX for real-time interactivity
- **Email delivery** — Weekly plans, daily briefings, post-workout reports, and weekly recaps

## Getting Started

### Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) package manager
- A Garmin Connect account (for biometric data)
- An OpenRouter API key with prepaid credits (for AI coaching)

### Installation

```bash
# Clone the repository
git clone https://github.com/your-username/mycoach.git
cd mycoach

# Install dependencies
uv sync --dev

# Configure environment
cp .env.example .env
# Edit .env with your credentials (Garmin, Claude API key, etc.)

# Run database migrations
uv run alembic upgrade head
```

### Running

```bash
# Start the development server
uv run uvicorn src.mycoach.main:app --reload
```

The app will be available at `http://localhost:8000`.

### Importing Gym Data

Export your workouts from the Hevy app (Profile > Settings > Export Workouts), then upload the CSV via the PWA or the API:

```bash
curl -X POST http://localhost:8000/api/sources/hevy/import \
  -F "file=@hevy_export.csv"
```

### Configuring Mesocycles

Mesocycles are periodized training blocks (typically 4-6 weeks) that tell the AI coach where you are in your training cycle. Each sport can have one active mesocycle with three phases:

| Phase | Purpose |
|-------|---------|
| **Build** | Progressive overload — increasing volume and intensity each week |
| **Peak** | Highest intensity — performance testing and competition prep |
| **Deload** | Reduced volume — recovery and adaptation before the next block |

Navigate to `/mesocycles` in the PWA to create and manage mesocycles. For each sport, you configure:

- **Block length** — how many weeks the cycle lasts (e.g., 4)
- **Current week** — where you are in the block (e.g., week 3 of 4)
- **Phase** — build, peak, or deload
- **Start date** — when the block began
- **Progression rules** — optional JSON with sport-specific parameters (e.g., `{"weight_increment_kg": 2.5}`)

The mesocycle context is included in weekly plan generation prompts (`gym_adjustment` and `cardio_plan`). Without a mesocycle configured, the LLM falls back to general progressive programming. With one configured, it tailors volume, intensity, and exercise selection to your current phase and week position — e.g., pushing harder in build week 3 vs. cutting volume in a deload week.

You can also manage mesocycles via the REST API:

```bash
# Create a mesocycle
curl -X POST http://localhost:8000/api/mesocycles \
  -H "Content-Type: application/json" \
  -d '{"sport": "gym", "block_length_weeks": 4, "start_date": "2026-03-03", "phase": "build"}'

# List all mesocycles
curl http://localhost:8000/api/mesocycles

# Update phase and week
curl -X PUT http://localhost:8000/api/mesocycles/gym \
  -H "Content-Type: application/json" \
  -d '{"phase": "deload", "current_week": 4}'

# Delete a mesocycle
curl -X DELETE http://localhost:8000/api/mesocycles/gym
```

## Configuration

All configuration is via environment variables (or a `.env` file). See `.env.example` for the full list. Key settings:

| Variable | Description |
|----------|-------------|
| `MYCOACH_DB_URL` | Database connection string |
| `MYCOACH_GARMIN_EMAIL` | Garmin Connect email |
| `MYCOACH_GARMIN_PASSWORD` | Garmin Connect password |
| `MYCOACH_LLM_PROVIDER` | `openrouter` (default) or `claude_code` |
| `MYCOACH_OPENROUTER_API_KEY` | OpenRouter API key; boot fails without it when the provider is `openrouter`. Spend is capped by the prepaid credits (keep auto top-up off). Requests demand zero data retention, but OpenRouter still routes to "Safety Retention" endpoints unless the account's privacy setting is **ZDR only**, so set it |
| `MYCOACH_OPENROUTER_MODEL_DAILY` | OpenRouter model for every operation except `cardio-plan` |
| `MYCOACH_OPENROUTER_MODEL_WEEKLY` | OpenRouter model for `cardio-plan` |
| `MYCOACH_EMAIL_ENABLED` | Enable email delivery |
| `LANGFUSE_BASE_URL` | Langfuse server, e.g. `http://langfuse-web:3000` over the `langfuse-ingest` network (a deploy *variable*, not a secret) |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | Keys of the `mycoach` Langfuse project. Tracing is on only when all three Langfuse variables are set; the boot log says which |

## More docs

- [Architecture](docs/architecture.md): tech stack, project structure, data pipeline, decisions
- [Deployment](docs/deployment.md): HTTPS for the logger PWA, homelab-edge, Android install
- [Development](docs/development.md): tests, lint, migrations, scripts, tracing and evals

## License

Private project. All rights reserved.
