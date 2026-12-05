"""The scheduler: one tick a minute that runs whatever is due on the athlete's clock (#288)."""

from datetime import UTC, date, datetime, time
from typing import Any

import pytest

from mycoach.clock import Clock, TripZone, set_clock
from mycoach.config import Settings
from mycoach.models.life_context import Equipment, LifeContextEpisode
from mycoach.scheduler import scheduler as scheduler_module
from mycoach.scheduler.scheduler import (
    TICK_JOB,
    _due_now,
    briefing_poll_due,
    create_scheduler,
    dispatch,
    next_run,
    slots,
)
from tests.conftest import test_session


def test_create_scheduler_registers_one_tick() -> None:
    """The jobs are no longer cron triggers fixed to one zone; a tick reads the clock."""
    scheduler = create_scheduler(Settings())

    assert {job.id for job in scheduler.get_jobs()} == {TICK_JOB}
    tick = scheduler.get_job(TICK_JOB)
    assert tick.coalesce is True
    assert tick.max_instances == 1


def test_scheduler_not_started() -> None:
    assert not create_scheduler(Settings()).running


def test_slots_read_the_configured_times_and_days() -> None:
    settings = Settings(
        scheduler_sync_hour=5,
        scheduler_sync_minute=45,
        scheduler_weekly_plan_day="sat",
        scheduler_weekly_plan_hour=20,
        scheduler_weekly_plan_minute=30,
        scheduler_weekly_recap_day="sun",
        scheduler_weekly_recap_hour=9,
        scheduler_weekly_recap_minute=15,
    )
    by_job = {s.job: s for s in slots(settings)}

    assert by_job["garmin_sync"].at == time(5, 45) and by_job["garmin_sync"].weekday is None
    assert (by_job["weekly_plan"].at, by_job["weekly_plan"].weekday) == (time(20, 30), 5)
    assert (by_job["weekly_recap"].at, by_job["weekly_recap"].weekday) == (time(9, 15), 6)


def test_the_briefing_polls_every_quarter_hour_across_its_window() -> None:
    settings = Settings(scheduler_briefing_hour=9)

    assert briefing_poll_due(settings, datetime(2026, 12, 7, 9, 15))
    assert briefing_poll_due(settings, datetime(2026, 12, 7, 20, 45))
    assert not briefing_poll_due(settings, datetime(2026, 12, 7, 9, 20))
    assert not briefing_poll_due(settings, datetime(2026, 12, 7, 8, 45))
    assert not briefing_poll_due(settings, datetime(2026, 12, 7, 21, 0))


def test_rejects_a_briefing_hour_that_could_never_generate() -> None:
    """Between the two cutoffs the polls run but never generate anything.

    A silent no-op is the exact class of failure the retry window exists to
    remove, so it fails loudly at startup instead — naming the setting.
    """
    with pytest.raises(ValueError, match="MYCOACH_SCHEDULER_BRIEFING_HOUR=14"):
        create_scheduler(Settings(scheduler_briefing_hour=14))


def test_rejects_a_briefing_hour_past_the_evaluation_cutoff() -> None:
    with pytest.raises(ValueError, match="could ever be generated"):
        create_scheduler(Settings(scheduler_briefing_hour=21))


def test_next_run_follows_a_trip_clock() -> None:
    clock = Clock("Europe/London", [TripZone(date(2026, 12, 7), None, "Asia/Tokyo")])
    settings = Settings(scheduler_sync_hour=6, scheduler_sync_minute=0)

    upcoming = next_run("garmin_sync", settings, clock, datetime(2026, 12, 8, 12, tzinfo=UTC))

    assert upcoming is not None
    assert (upcoming.hour, upcoming.tzinfo.key) == (6, "Asia/Tokyo")  # type: ignore[union-attr]


class _Recorder:
    def __init__(self) -> None:
        self.added: list[dict[str, Any]] = []

    def add_job(self, func: Any, **kwargs: Any) -> None:
        self.added.append(kwargs)


def test_dispatch_does_not_start_a_job_that_is_still_running() -> None:
    recorder = _Recorder()
    try:
        assert dispatch(recorder, "weekly_plan", date(2026, 12, 6))
        assert not dispatch(recorder, "weekly_plan", date(2026, 12, 6))
    finally:
        scheduler_module._running.clear()
    assert len(recorder.added) == 1


async def test_the_tick_reads_the_trip_from_the_database() -> None:
    """London→Tokyo from Monday: Sunday's 18:00 plan is caught up at Tokyo midnight."""
    async with test_session() as session:
        session.add(
            LifeContextEpisode(
                user_id=1,
                kind="travel",
                started_on=date(2026, 12, 7),
                equipment=Equipment.HOTEL_GYM,
                timezone="Asia/Tokyo",
                no_training=False,
            )
        )
        await session.commit()
    try:
        due = await _due_now(Settings(), now=datetime(2026, 12, 6, 15, 0, tzinfo=UTC))
    finally:
        set_clock(None)

    assert ("weekly_plan", date(2026, 12, 6)) in due
