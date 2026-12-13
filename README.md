# MyCoach

[![Python quality](https://github.com/ffrt-labs/mycoach/actions/workflows/quality.yml/badge.svg)](https://github.com/ffrt-labs/mycoach/actions/workflows/quality.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

**A personal AI coach that reads your Garmin and gym data through published research, not guesswork.**

<img src="docs/superpowers/specs/assets/2026-12-03-mobile-email/after/daily_briefing-344-light.png" alt="The daily briefing email on a phone: readiness verdict, the session to do today, a guardrail for tomorrow, last night's sleep and recovery, and tonight's habits" width="300" align="right">

MyCoach pulls health metrics and activities from Garmin Connect and gym sets from its own offline logger. It turns them into a weekly training plan, a morning briefing, post-workout feedback and a weekly recap, delivered as a phone-first web app and as email.

It is built for one athlete training across gym, swimming, padel and running. Two rules shape every piece of advice:

- **Code computes the numbers and the LLM interprets them.** HRV against your baseline, resting-HR trend, weekly Zone 2 minutes, sleep regularity and the rest are calculated by code and shown as they are. The model writes the judgment around them and never invents a figure.
- **Every metric, threshold and habit rule must cite a source.** Peer-reviewed research comes first and expert syntheses second. Device scores are used as context only. See [Methodology](#methodology).

<br clear="right">

## Coaching principles

The coach's habit advice comes from a versioned set of **Coaching principles**, taken from the *Huberman Lab Neural Network Digest Vol. 1* (Toolkit for Sleep, Foundational Fitness Protocol, The Science & Use of Cold Exposure) and Huberman Lab's *The Daily Blueprint*. They cover sleep timing, recovering from a poor night, caffeine and alcohol, naps, training time of day, Zone 2 volume, walking after meals, cold exposure, jet lag, illness and stress.

Each principle names the **data that triggers it**, and the coach raises one only when your data gives a reason:

> *Wake at the same time every day.* **When:** wake times in the health data vary by more than about 1 h.
>
> *Weekly Zone 2 target 180–200 min.* **When:** this week's Zone 2 minutes are well short of the target.
>
> *No caffeine 8–10 h before bed.* **When:** sleep score is poor or awake time long, and you mention caffeine or a late pre-workout drink.

The coach never repeats a principle you already follow, and it never recommends a supplement or a dose. The principles are part of every coaching prompt, versioned like the prompts themselves, in [`prompts/principles/v2.md`](src/mycoach/prompts/principles/v2.md).

Under the methodology, both are expert syntheses (tier 2). Each principle is traced back to primary research ([#285](https://github.com/ffrt-labs/mycoach/issues/285)) in [docs/research/coaching-principles.md](docs/research/coaching-principles.md) and [docs/research/daily-blueprint.md](docs/research/daily-blueprint.md).

## Features

### Coaching
- **Daily briefing.** A readiness verdict, the session to do today (picked from the week's open sessions), guardrails for tomorrow, last night's sleep and recovery, and tonight's habits.
- **Weekly plan.** Your routine's gym days with weights and RPE adjusted from last week's performance, plus cardio sessions designed around your goals, availability and mesocycle phase. Each session has an intent (strength, aerobic base, threshold, intervals, recovery, skill).
- **Post-workout analysis.** Actual against planned, time in HR zones, training effect and what to change next time. It runs once the activity has settled across all its sources.
- **Weekly recap.** Completion per Mon–Sun week, with Substitutions (an unplanned activity that delivered the planned stimulus) counted separately, and a look at the last four weeks.
- **Life context.** Tell the coach you're ill or travelling. Sick days excuse sessions, a Ramp-back eases you in afterwards, and trips adapt the plan to the equipment you'll have and apply jet-lag advice.
- **Mesocycles.** Build, peak and deload blocks per sport, which set the volume and intensity the plan aims for.

### Evidence-based tracking
Every one of these is computed by code and backed by a citation in [the research notes](docs/research/health-metrics.md):
- **VO2max trend**: 8 weekly means, because a single Garmin estimate is noise
- **Weekly Zone 2 minutes** against a target (default 180)
- **Resting HR**: 7-day average and trend
- **HRV**: the 7-day average against your personal baseline band
- **Sleep regularity**: how much your wake time moves across the week
- **Daily steps**: 7-day average against a target (default 10,000)
- **Waist, waist-to-height and weight trend**, entered on the Body page
- **Strength tests**: grip, dead hang and farmer's carry, due every 90 days

### Logging and data
- **Offline gym logger.** An installable PWA for the gym floor. It shows the week's prescriptions, works without signal and syncs when you're back on Wi-Fi.
- **Garmin Connect sync.** Daily health metrics and activities. Weight entered in MyCoach is pushed to Garmin.

### Delivery and observability
- **Phone-first web app** (HTMX) and **email**, laid out for phones and dark mode.
- **Grafana dashboards** over read-only Analytics views of your data.
- **Langfuse tracing.** Every coaching run is one trace with code-computed quality scores. Prompts are versioned in Langfuse, and a change can be tested on a dataset before it's promoted.
- **Privacy.** Health context goes only to an LLM provider that keeps no data and doesn't train on it ([ADR 0004](docs/adr/0004-coaching-provider-must-not-train-on-health-context.md)).

## Methodology

MyCoach ranks its sources: **peer-reviewed research** (meta-analyses, cohort studies, RCTs) above **expert syntheses** (such as the Huberman Lab Digest), and **device-proprietary scores** (Body Battery, Training Readiness) as context only. Associations are described as associations, never as causes. Every number the coach reads is computed by code from the data, and every rule names the data that triggers it.

How data becomes advice, the evidence tiers, the limits, and the checklist every new metric or rule has to pass are in **[docs/METHODOLOGY.md](docs/METHODOLOGY.md)**. The per-metric evidence is in [docs/research/health-metrics.md](docs/research/health-metrics.md).

## Quick start

You need Python 3.11+, [uv](https://docs.astral.sh/uv/), a Garmin Connect account and an [OpenRouter](https://openrouter.ai) API key with prepaid credits.

```bash
git clone git@github.com:ffrt-labs/mycoach.git && cd mycoach
uv sync --dev
cp .env.example .env              # then fill in the values below
uv run python -m mycoach.tools.migrate
uv run uvicorn src.mycoach.main:app --reload
```

Open <http://localhost:8000>. Local development uses SQLite. Production runs on Postgres with Docker Compose (see [deployment](docs/deployment.md)).

## Configuration

Everything is configured through environment variables, and [`.env.example`](.env.example) documents every one. The ones you need first:

| Variable | Purpose |
|----------|---------|
| `MYCOACH_ENCRYPTION_KEY` | Encrypts stored credentials. Generate one with the command in `.env.example` |
| `MYCOACH_GARMIN_EMAIL` / `MYCOACH_GARMIN_PASSWORD` | Garmin Connect login |
| `MYCOACH_OPENROUTER_API_KEY` | LLM access. Set the OpenRouter account's privacy setting to **ZDR only** and keep auto top-up off |
| `MYCOACH_EMAIL_ENABLED` | Turns on email delivery (Resend or SMTP) |
| `LANGFUSE_BASE_URL` / `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | Optional tracing. It's on only when all three are set |

## Documentation

| Doc | What's in it |
|-----|--------------|
| [METHODOLOGY.md](docs/METHODOLOGY.md) | Evidence hierarchy, how data becomes advice, the rule for adding metrics and rules |
| [research/health-metrics.md](docs/research/health-metrics.md) | The evidence behind each tracked metric |
| [CONTEXT.md](CONTEXT.md) | Domain vocabulary: Canonical activity, Completion, Substitution, Coach note… |
| [architecture.md](docs/architecture.md) | Stack, code layout, data ingestion, coaching runs, prompts |
| [deployment.md](docs/deployment.md) | Docker Compose, HTTPS for the logger, installing on Android |
| [development.md](docs/development.md) | Tests, lint, migrations, scripts, tracing and evals |
| [adr/](docs/adr/) | Architecture decision records |

## License

Private project. All rights reserved.
