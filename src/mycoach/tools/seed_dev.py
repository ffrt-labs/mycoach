"""Give a fresh dev-safe database a realistic athlete (#304).

    MYCOACH_ENV=dev-safe python -m mycoach.tools.seed_dev     # or: make seed

User 1 gets a gym routine, a standing weekly availability and ``HISTORY_DAYS`` days of
synthetic history ending today on the athlete's clock: a Garmin health snapshot each day,
Garmin swims and runs on the availability's cardio days, and Logger gym sessions with their
performed sets on its gym days. Then the fake LLM provider coaches it once: this week's and
last week's plans, last week's recap and an analysis of the latest gym session, so the
plan, history and insight pages have something to show. Today's briefing is left to the
dashboard button.

Observed health facts go through the paths real data takes, never into tables directly:
the health snapshots and Garmin activities through ``health.sync_garmin`` with the dev-safe
Garmin source (``FakeGarminClient``, whose data comes from ``sources/garmin/synthetic.py``),
so a later dev-safe sync over the same days finds everything already there; the gym
sessions through the Logger's push (``WorkoutImportBatch`` into ``log_workouts``). Those
paths are idempotent, so seeding twice adds nothing. The data is deterministic: the same
days get the same numbers on every run.

It refuses to run outside dev-safe and test, so it can never write into a real database.
"""

from __future__ import annotations

import asyncio
import logging
import random
import sys
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import database, health
from mycoach.clock import current_clock
from mycoach.coaching.athlete import athlete_id_for
from mycoach.coaching.engine import CoachingEngine
from mycoach.coaching.exceptions import PipelineSkip
from mycoach.coaching.providers.fake import FakeLLMClient
from mycoach.coaching.workout_log import log_workouts
from mycoach.config import get_settings
from mycoach.dev_safe import DEV_USER_ID, ensure_dev_user
from mycoach.models.availability import DefaultAvailability
from mycoach.models.routine import RoutineDay, RoutineExercise, WorkoutRoutine
from mycoach.schemas.workout_import import WorkoutImportBatch
from mycoach.sources.garmin import GarminSource
from mycoach.sources.garmin.fake import FakeGarminClient

logger = logging.getLogger(__name__)

SEED = 304
"""The random seed: every run makes the same athlete."""

HISTORY_DAYS = 30
"""Days of history, today included."""

ROUTINE_NAME = "Dev upper/lower"

_LOGGER_NAMESPACE = uuid.UUID("5eed0304-0000-4000-8000-000000000000")
"""Gym sessions get the Logger's kind of id (a UUID), derived from their day."""


class SeedRefusedError(RuntimeError):
    """The seed was asked to run where it could touch real data."""


@dataclass(frozen=True)
class _Exercise:
    exercise_id: str
    title: str
    sets: int
    reps: int
    start_kg: float
    step_kg: float
    """Added each week: the athlete progresses."""


@dataclass(frozen=True)
class _GymDay:
    name: str
    weekday: int
    exercises: tuple[_Exercise, ...]


GYM_DAYS = (
    _GymDay(
        "Upper",
        0,
        (
            _Exercise(
                "Barbell_Bench_Press_-_Medium_Grip",
                "Barbell Bench Press - Medium Grip",
                4,
                8,
                70,
                2.5,
            ),
            _Exercise("Bent_Over_Barbell_Row", "Bent Over Barbell Row", 4, 8, 60, 2.5),
            _Exercise("Barbell_Shoulder_Press", "Barbell Shoulder Press", 3, 8, 40, 1.25),
            _Exercise("Pullups", "Pullups", 3, 8, 0, 0),
        ),
    ),
    _GymDay(
        "Lower",
        3,
        (
            _Exercise("Barbell_Squat", "Barbell Squat", 4, 6, 90, 2.5),
            _Exercise("Barbell_Deadlift", "Barbell Deadlift", 3, 5, 110, 5),
            _Exercise("Leg_Press", "Leg Press", 3, 10, 150, 5),
            _Exercise("Dumbbell_Lunges", "Dumbbell Lunges", 3, 10, 16, 1),
        ),
    ),
)

DEFAULT_AVAILABILITY: tuple[tuple[int, str], ...] = (
    (0, "gym"),
    (1, "swimming"),
    (2, "running"),
    (3, "gym"),
    (5, "running"),
)
"""(weekday, sport): Monday is 0. Friday and Sunday are rest days."""


GYM_START = time(18, 30)
GYM_MINUTES = 60


@dataclass(frozen=True)
class SeedSummary:
    athlete_id: int
    health_days: int
    activities_created: int
    gym_sessions_created: int
    coaching_runs: int


def _require_safe_env() -> None:
    settings = get_settings()
    if not (settings.dev_safe or settings.env == "test"):
        raise SeedRefusedError(
            f"seed_dev only runs in dev-safe or test (MYCOACH_ENV is {settings.env!r}); "
            "it would write a synthetic athlete into a real database"
        )


def _history(today: date) -> list[date]:
    return [today - timedelta(days=n) for n in range(HISTORY_DAYS - 1, -1, -1)]


def _rng(*parts: object) -> random.Random:
    """A generator for one thing on one day: the same day always gets the same numbers."""
    return random.Random("|".join(map(str, (SEED, *parts))))


def _gym_days(days: list[date]) -> Iterator[tuple[date, _GymDay]]:
    by_weekday = {g.weekday: g for g in GYM_DAYS}
    for day in days:
        if day.weekday() in by_weekday:
            yield day, by_weekday[day.weekday()]


def logger_batch(days: list[date], zone: ZoneInfo) -> WorkoutImportBatch:
    """The gym sessions on ``days``, as the Logger pushes them (its wire shape)."""
    first = days[0]
    workouts = []
    for day, gym in _gym_days(days):
        r = _rng("gym", day.isoformat())
        week = (day - first).days // 7
        start = datetime.combine(day, GYM_START, tzinfo=zone)
        sets: list[dict[str, Any]] = []
        for exercise in gym.exercises:
            weight = exercise.start_kg + exercise.step_kg * week
            for _ in range(exercise.sets):
                sets.append(
                    {
                        "exercise_id": exercise.exercise_id,
                        "exercise_title": exercise.title,
                        "set_index": len(sets),
                        "weight_kg": weight or None,
                        "reps": exercise.reps - r.choice((0, 0, 0, 1)),
                        "rpe": r.choice((7, 7.5, 8, 8.5)),
                    }
                )
        workouts.append(
            {
                "title": gym.name,
                "external_id": str(uuid.uuid5(_LOGGER_NAMESPACE, day.isoformat())),
                "start_time": start.isoformat(),
                "end_time": (start + timedelta(minutes=GYM_MINUTES)).isoformat(),
                "sets": sets,
            }
        )
    return WorkoutImportBatch.model_validate({"source": "logger", "workouts": workouts})


async def _seed_athlete(session: AsyncSession) -> int:
    await ensure_dev_user(session)
    return await athlete_id_for(session, DEV_USER_ID)


async def _seed_routine(session: AsyncSession) -> None:
    existing = await session.execute(
        select(WorkoutRoutine.id).where(
            WorkoutRoutine.user_id == DEV_USER_ID, WorkoutRoutine.name == ROUTINE_NAME
        )
    )
    if existing.first() is not None:
        return
    routine = WorkoutRoutine(user_id=DEV_USER_ID, name=ROUTINE_NAME, is_active=True)
    for order, gym in enumerate(GYM_DAYS):
        day = RoutineDay(name=gym.name, day_of_week=gym.weekday, order_index=order)
        for index, exercise in enumerate(gym.exercises):
            day.exercises.append(
                RoutineExercise(
                    exercise_id=exercise.exercise_id,
                    exercise_name=exercise.title,
                    sets=exercise.sets,
                    rep_range=f"{exercise.reps - 2}-{exercise.reps}",
                    order_index=index,
                )
            )
        routine.days.append(day)
    session.add(routine)
    await session.commit()


async def _seed_availability(session: AsyncSession) -> None:
    existing = await session.execute(
        select(DefaultAvailability.id).where(DefaultAvailability.user_id == DEV_USER_ID)
    )
    if existing.first() is not None:
        return
    for weekday, sport in DEFAULT_AVAILABILITY:
        session.add(DefaultAvailability(user_id=DEV_USER_ID, day_of_week=weekday, sport=sport))
    await session.commit()


async def _latest_gym_session(athlete_id: int) -> str | None:
    page = await health.list_activities(athlete_id, sport="gym", per_page=1)
    items: list[dict[str, Any]] = page["items"]
    return str(items[0]["external_id"]) if items else None


async def _coach(session: AsyncSession, athlete_id: int, today: date) -> int:
    """Run the coaching a real week would have produced, with the fake provider.

    Each run is skipped when its insight or plan already exists, so a re-seed adds none.
    """
    engine = CoachingEngine(llm_client=FakeLLMClient())
    this_monday = today - timedelta(days=today.weekday())
    last_monday = this_monday - timedelta(days=7)
    runs = 0

    async def attempt(name: str, run: Any) -> None:
        nonlocal runs
        try:
            await run
            runs += 1
        except PipelineSkip as skipped:
            await session.rollback()
            logger.info("Seed: %s skipped: %s", name, skipped)

    await attempt(
        "last week's plan", engine.generate_weekly_plan(session, DEV_USER_ID, last_monday)
    )
    await attempt(
        "this week's plan", engine.generate_weekly_plan(session, DEV_USER_ID, this_monday)
    )
    await attempt(
        "last week's recap", engine.generate_weekly_recap(session, DEV_USER_ID, last_monday)
    )
    gym = await _latest_gym_session(athlete_id)
    if gym is not None:
        await attempt(
            "post-workout analysis",
            engine.generate_post_workout_analysis(session, DEV_USER_ID, gym),
        )
    return runs


async def seed() -> SeedSummary:
    """Seed user 1 into the configured database. Idempotent; refuses outside dev-safe/test."""
    _require_safe_env()
    zone = ZoneInfo(get_settings().timezone)
    today = current_clock().today()
    days = _history(today)

    await health.sync_exercise_catalogue()
    async with database.async_session() as session:
        athlete_id = await _seed_athlete(session)
        await _seed_routine(session)
        await _seed_availability(session)

        batch = logger_batch([d for d in days if d < today], zone)
        logged = await log_workouts(
            session, DEV_USER_ID, batch.to_dataclasses(), source=batch.source
        )
        # The fake client even under MYCOACH_ENV=test, where GarminSource() would pick the
        # real one: the seed never reaches Garmin.
        synced = await health.sync_garmin(
            athlete_id,
            GarminSource(FakeGarminClient()),
            since=datetime.combine(days[0], time()),
        )
        runs = await _coach(session, athlete_id, today)

    summary = SeedSummary(
        athlete_id=athlete_id,
        health_days=synced.result.health_snapshots_created + synced.result.health_snapshots_updated,
        activities_created=synced.result.activities_created,
        gym_sessions_created=logged.activities_created,
        coaching_runs=runs,
    )
    logger.info("Seeded the dev athlete: %s", summary)
    return summary


async def _create_and_seed() -> SeedSummary:
    import mycoach.models  # noqa: F401 - register every table before create_all

    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)
    try:
        return await seed()
    finally:
        await database.engine.dispose()


def main(argv: list[str] | None = None) -> int:
    try:
        _require_safe_env()
    except SeedRefusedError as refused:
        print(f"Refusing to seed: {refused}", file=sys.stderr)
        return 2
    summary = asyncio.run(_create_and_seed())
    print(
        f"Seeded athlete {summary.athlete_id} into {get_settings().db_url}: "
        f"{summary.health_days} health days, {summary.gym_sessions_created} new gym sessions, "
        f"{summary.activities_created} new Garmin activities, "
        f"{summary.coaching_runs} coaching runs"
    )
    return 0


__all__ = ["SeedRefusedError", "SeedSummary", "main", "seed"]

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
