"""Which scheduled jobs are due now, on the athlete's clock (#288).

The jobs used to be APScheduler cron triggers, each fixed to one zone when added. The
athlete's clock now moves with a trip's time zone (``mycoach.clock``), so a one-minute
tick asks this module instead: for each job's slot (a wall time, daily or on one weekday),
has the slot's instant passed on the clock, and is there no run for it yet?

* **Exactly once per local day** (per local week for the weekly jobs). A run counts for
  a slot when it was recorded for the slot's day (``JobRun.local_day``/``local_week``) and
  started at or after the slot's first instant, so a switch that repeats a wall time
  (flying west) cannot run a job twice, and a manual run earlier in the day does not
  stand in for the scheduled one.
* **Catch-up.** A slot a switch skipped (flying east, the wall time never happens on
  either clock) is due at the switch itself. A slot missed because the container was
  down is due for ``grace`` after its instant, as the cron jobs' ``misfire_grace_time``
  was, so a restart at 22:00 does not replay the morning.

Pure: the clock, the time and the recent runs come in, the due runs go out.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from mycoach.clock import Clock

__all__ = ["DueRun", "RunRecord", "Slot", "due_runs", "slot_instants", "week_of"]

DEFAULT_GRACE = timedelta(hours=1)


def week_of(day: date) -> date:
    """The Monday of ``day``'s week: the key of a weekly job's run."""
    return day - timedelta(days=day.weekday())


@dataclass(frozen=True)
class Slot:
    """A job's place on the athlete's clock: ``at`` every day, or on ``weekday`` only."""

    job: str
    at: time
    weekday: int | None = None  # date.weekday(); None is daily
    grace: timedelta = DEFAULT_GRACE

    @property
    def weekly(self) -> bool:
        return self.weekday is not None

    def falls_on(self, day: date) -> bool:
        return self.weekday is None or day.weekday() == self.weekday


@dataclass(frozen=True)
class RunRecord:
    """What the due-check needs of a ``JobRun`` row."""

    job: str
    started_at: datetime  # aware UTC
    local_day: date | None
    local_week: date | None


@dataclass(frozen=True)
class DueRun:
    """A slot to run now: its job, the local day it is for, and when it fell due."""

    job: str
    day: date
    at: datetime
    caught_up: bool = False
    """The switch skipped the slot's wall time, so it fell due at the switch."""


def slot_instants(slot: Slot, day: date, clock: Clock) -> list[tuple[datetime, bool]]:
    """Every instant ``day``'s slot happens on the clock, earliest first.

    Usually one. Two when a switch repeats the wall time; none on the clock itself
    when a switch jumps over it, and then the switch is the one instant, flagged True.
    """
    wall = datetime.combine(day, slot.at)
    found: list[tuple[datetime, bool]] = []
    for segment in clock.segments:
        instant = wall.replace(tzinfo=segment.zone).astimezone(UTC)
        if segment.contains(instant):
            found.append((instant, False))
    if not found:
        found = [(s.at, True) for s in clock.switches if s.wall_before < wall < s.wall_after]
    return sorted(found)


def _done(slot: Slot, day: date, first: datetime, runs: Sequence[RunRecord]) -> bool:
    for run in runs:
        if run.job != slot.job or run.started_at < first:
            continue
        if slot.weekly and run.local_week == week_of(day):
            return True
        if not slot.weekly and run.local_day == day:
            return True
    return False


def due_runs(
    slots: Iterable[Slot], clock: Clock, now: datetime, runs: Iterable[RunRecord]
) -> list[DueRun]:
    """The slots due at ``now`` (aware) with no run yet, oldest first."""
    runs = list(runs)
    slots = list(slots)
    longest = max((s.grace for s in slots), default=DEFAULT_GRACE)
    first_day = clock.today(now - longest - timedelta(days=1))
    last_day = clock.today(now)
    due: list[DueRun] = []
    for slot in slots:
        day = first_day
        while day <= last_day:
            if slot.falls_on(day):
                instants = slot_instants(slot, day, clock)
                if instants and not _done(slot, day, instants[0][0], runs):
                    for at, caught_up in instants:
                        if at <= now < at + slot.grace:
                            due.append(DueRun(slot.job, day, at, caught_up))
                            break
            day += timedelta(days=1)
    return sorted(due, key=lambda d: d.at)
