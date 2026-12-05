"""APScheduler setup — configures and manages the background scheduler.

The scheduler runs five jobs as part of the daily coaching pipeline:
1. Garmin sync (default 6:00 AM) — fetch health + activity data
2. Daily briefing (default from 9:30 AM) — a poll, not a single shot. Every
   15 minutes it syncs Garmin and, if the data has arrived, generates the
   briefing; it stops generating at 14:00 and stops watching at 20:00. The
   standalone 6:00 AM sync runs before Garmin has finalised the night's sleep,
   so the briefing cannot rely on it, and the watch's own upload can land hours
   later still — hence a window rather than a moment.
3. Post-workout analysis (default 7:00 AM) — analyze new activities after sync
4. Weekly plan (default Sunday 6:00 PM) — generate next week's training plan
5. Weekly recap (default Monday 7:00 AM) — recap the previous week

Since #288 the jobs follow the athlete's clock (``mycoach.clock``): home time, or a
trip's time zone. APScheduler's cron triggers are fixed to one zone, so there is a
single one-minute tick instead, which reads the clock and asks ``scheduler.due`` which
slots have come round without a run, and polls the briefing every 15 minutes of the
athlete's local time across its window.

Gym workouts arrive via Hevy CSV import or the offline companion logger
(POST /api/sources/import/workouts), not a scheduled sync.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta

from apscheduler.schedulers.background import BackgroundScheduler  # type: ignore[import-untyped]
from sqlalchemy import select

from mycoach import database
from mycoach.clock import Clock, current_clock, refresh_clock
from mycoach.config import Settings, get_settings
from mycoach.models.job_run import JobRun
from mycoach.scheduler.briefing_window import (
    BRIEFING_JOB,
    EVALUATE_CUTOFF,
    GENERATE_CUTOFF,
    POLL_INTERVAL_MINUTES,
)
from mycoach.scheduler.due import RunRecord, Slot, due_runs, slot_instants
from mycoach.scheduler.jobs import (
    _run_async,
    job_daily_briefing_poll,
    job_garmin_sync,
    job_post_workout_analysis,
    job_weekly_plan,
    job_weekly_recap,
)

logger = logging.getLogger(__name__)

TICK_JOB = "clock_tick"

# Day name → date.weekday()
DAY_MAP = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}

RUNNERS: dict[str, Callable[[date | None], None]] = {
    "garmin_sync": job_garmin_sync,
    BRIEFING_JOB: job_daily_briefing_poll,
    "post_workout_analysis": job_post_workout_analysis,
    "weekly_plan": job_weekly_plan,
    "weekly_recap": job_weekly_recap,
}
"""Every job the scheduler runs, by the id the API and ``job_runs`` know it by."""

# Jobs dispatched and not yet finished. A run's row is written when it ends, so
# without this a tick a minute into a long job would see no run and start another.
_running: set[str] = set()
_running_lock = threading.Lock()


def _weekday(name: str) -> int:
    return DAY_MAP.get(name.lower()[:3], 6)


def slots(settings: Settings) -> list[Slot]:
    """The once-a-day and once-a-week jobs' places on the athlete's clock."""
    return [
        Slot("garmin_sync", time(settings.scheduler_sync_hour, settings.scheduler_sync_minute)),
        Slot(
            "post_workout_analysis",
            time(settings.scheduler_post_workout_hour, settings.scheduler_post_workout_minute),
        ),
        Slot(
            "weekly_plan",
            time(settings.scheduler_weekly_plan_hour, settings.scheduler_weekly_plan_minute),
            weekday=_weekday(settings.scheduler_weekly_plan_day),
        ),
        Slot(
            "weekly_recap",
            time(settings.scheduler_weekly_recap_hour, settings.scheduler_weekly_recap_minute),
            weekday=_weekday(settings.scheduler_weekly_recap_day),
        ),
    ]


def briefing_poll_due(settings: Settings, local: datetime) -> bool:
    """Is ``local`` (the athlete's wall time) one of the briefing window's polls?

    Every quarter hour from the briefing hour to the evaluation cutoff, as the cron
    trigger was. Whether a poll does anything is ``briefing_window``'s call.
    """
    return (
        local.minute % POLL_INTERVAL_MINUTES == 0
        and settings.scheduler_briefing_hour <= local.hour <= EVALUATE_CUTOFF.hour
    )


def create_scheduler(settings: Settings) -> BackgroundScheduler:
    """Create the background scheduler: one tick a minute that runs what is due.

    Jobs are not started — call scheduler.start() to begin execution.
    """
    # Checked before a single job is added, because both failure modes without
    # it are worse than a startup error. An hour between the two cutoffs would
    # poll perfectly validly and then silently never generate anything, which is
    # the class of silent failure the briefing window exists to remove.
    if settings.scheduler_briefing_hour >= GENERATE_CUTOFF.hour:
        raise ValueError(
            f"MYCOACH_SCHEDULER_BRIEFING_HOUR={settings.scheduler_briefing_hour} is "
            f"at or after the {GENERATE_CUTOFF:%H:%M} briefing generation cutoff, so "
            f"no briefing could ever be generated. Set it earlier."
        )

    scheduler = BackgroundScheduler(timezone=UTC)
    scheduler.add_job(
        job_tick,
        "cron",
        args=[scheduler],
        id=TICK_JOB,
        second=0,
        # A tick missed while the container was down is replaced by the next one; the
        # due-check catches up whatever fell due in between (within each job's grace).
        misfire_grace_time=30,
        coalesce=True,
        max_instances=1,
        replace_existing=True,
    )

    logger.info(
        "Scheduler configured on the athlete's clock (home %s): sync=%02d:%02d, briefing "
        "polls %02d:%02d-%02d:00/%dm, post_workout=%02d:%02d, plan=%s@%02d:%02d, "
        "recap=%s@%02d:%02d",
        settings.timezone,
        settings.scheduler_sync_hour,
        settings.scheduler_sync_minute,
        settings.scheduler_briefing_hour,
        settings.scheduler_briefing_minute,
        EVALUATE_CUTOFF.hour,
        POLL_INTERVAL_MINUTES,
        settings.scheduler_post_workout_hour,
        settings.scheduler_post_workout_minute,
        settings.scheduler_weekly_plan_day,
        settings.scheduler_weekly_plan_hour,
        settings.scheduler_weekly_plan_minute,
        settings.scheduler_weekly_recap_day,
        settings.scheduler_weekly_recap_hour,
        settings.scheduler_weekly_recap_minute,
    )
    return scheduler


def job_tick(scheduler: BackgroundScheduler) -> None:
    """Once a minute: re-read the clock, then dispatch every job that is due."""
    for job, day in _run_async(_due_now(get_settings())):
        dispatch(scheduler, job, day)


async def _recent_runs(since: datetime) -> list[RunRecord]:
    async with database.async_session() as session:
        rows = (
            await session.execute(
                select(JobRun).where(JobRun.started_at >= since.replace(tzinfo=None))
            )
        ).scalars()
        return [
            RunRecord(r.job_name, r.started_at.replace(tzinfo=UTC), r.local_day, r.local_week)
            for r in rows
        ]


async def _due_now(settings: Settings, now: datetime | None = None) -> list[tuple[str, date]]:
    """What the tick should start at ``now``: (job id, local day) pairs.

    Refreshes the process's clock first, so a trip edited a minute ago is in force,
    and the API and pages read the same clock the scheduler acts on.
    """
    now = now or datetime.now(UTC)
    async with database.async_session() as session:
        clock = await refresh_clock(session)
    runs = await _recent_runs(now - timedelta(days=3))
    due = [(d.job, d.day) for d in due_runs(slots(settings), clock, now, runs)]
    local = clock.local(now)
    if briefing_poll_due(settings, local):
        due.append((BRIEFING_JOB, local.date()))
    return due


def dispatch(scheduler: BackgroundScheduler, job: str, day: date | None) -> bool:
    """Start ``job`` for local ``day`` on the scheduler's pool unless it is running.

    Returns whether it was started.
    """
    with _running_lock:
        if job in _running:
            logger.info("Scheduler: %s is still running; not starting another", job)
            return False
        _running.add(job)
    try:
        scheduler.add_job(_run_dispatched, args=[job, day], name=job, misfire_grace_time=None)
    except Exception:
        with _running_lock:
            _running.discard(job)
        raise
    return True


def _run_dispatched(job: str, day: date | None) -> None:
    try:
        RUNNERS[job](day)
    finally:
        with _running_lock:
            _running.discard(job)


def next_run(job: str, settings: Settings, clock: Clock, now: datetime) -> datetime | None:
    """When ``job`` next comes round on the clock as it stands (for the status API)."""
    if job == BRIEFING_JOB:
        start = now.astimezone(UTC).replace(second=0, microsecond=0)
        for minutes in range(1, 2 * 24 * 60):
            local = clock.local(start + timedelta(minutes=minutes))
            if briefing_poll_due(settings, local):
                return local
        return None
    slot = next((s for s in slots(settings) if s.job == job), None)
    if slot is None:
        return None
    today = clock.today(now)
    for offset in range(0, 15):
        day = today + timedelta(days=offset)
        if slot.falls_on(day):
            for at, _ in slot_instants(slot, day, clock):
                if at > now:
                    return clock.local(at)
    return None


def describe(job: str, settings: Settings) -> str:
    """A job's schedule in words, on the athlete's clock."""
    if job == BRIEFING_JOB:
        return (
            f"every {POLL_INTERVAL_MINUTES} min from {settings.scheduler_briefing_hour:02d}:00 "
            f"to {EVALUATE_CUTOFF:%H:%M}, athlete's local time"
        )
    slot = next(s for s in slots(settings) if s.job == job)
    when = "daily" if slot.weekday is None else list(DAY_MAP)[slot.weekday]
    return f"{when} at {slot.at:%H:%M}, athlete's local time"


def current_zone() -> str:
    return current_clock().zone_at().key
