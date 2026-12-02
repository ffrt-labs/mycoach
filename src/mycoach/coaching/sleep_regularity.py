"""Sleep regularity as the briefing shows it: how much the wake time moved over the 7
nights ending last night, with bedtime spread as context (#202).

Regularity predicts outcomes better than duration (Windred 2024), and Garmin's sleep
onset and offset are trustworthy where its staging isn't, so the spread is computed
here, rendered by code in the email and only interpreted by the LLM. Wake time is the
anchor the coaching principle names; the 60 min band edge is that principle's trigger.
Evidence: docs/research/health-metrics.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import sqrt
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.coaching.athlete import athlete_id_for
from mycoach.localtime import WEEKDAY_NAMES

WINDOW_NIGHTS = 7
MIN_NIGHTS = 5
"""An SD needs this many of the 7 nights to have the time it measures."""
REGULAR_MAX_MINUTES = 30
"""A wake-time SD at or under this is ``regular``."""
VARIABLE_MAX_MINUTES = 60
"""Over ``REGULAR_MAX_MINUTES`` and at or under this is ``variable``; over it is
``irregular``, which is when the wake-time principle fires ("more than about 1 h")."""

Status = Literal["regular", "variable", "irregular"]

_DAY_MINUTES = 24 * 60
_NOON = 12 * 60


@dataclass(frozen=True)
class SleepNight:
    day: date
    """The snapshot date: the morning the night ended."""
    bed_time: str | None
    wake_time: str | None

    @property
    def weekday(self) -> str:
        return WEEKDAY_NAMES[self.day.weekday()][:3]


@dataclass(frozen=True)
class SleepRegularitySummary:
    nights: list[SleepNight]
    """The 7 nights ending last night, oldest first."""
    nights_with_data: int
    """Nights with a wake time."""
    wake_sd_minutes: int | None
    """Population SD of the wake times, whole minutes (halves up); None with fewer than
    ``MIN_NIGHTS`` wake times."""
    bed_sd_minutes: int | None
    """The same for bedtimes, on their own ``MIN_NIGHTS`` rule; also None whenever the
    wake time SD is."""
    mean_wake_time: str | None
    """``HH:MM``; None without enough wake times."""
    status: Status | None
    """The band of ``wake_sd_minutes``; None without enough data."""

    @property
    def has_enough_data(self) -> bool:
        return self.nights_with_data >= MIN_NIGHTS


def _noon_minutes(hhmm: str) -> int:
    """Minutes since noon, so a night's times either side of midnight sit together:
    23:30 is 690 and 00:30 is 750, an hour apart, not 23 hours."""
    hour, minute = map(int, hhmm.split(":"))
    return (hour * 60 + minute - _NOON) % _DAY_MINUTES


def _half_up(value: float) -> int:
    return int(value + 0.5)


def _spread(times: list[str | None]) -> tuple[float, float] | None:
    """Mean and population SD in noon-axis minutes, or None under ``MIN_NIGHTS``."""
    minutes = [_noon_minutes(t) for t in times if t is not None]
    if len(minutes) < MIN_NIGHTS:
        return None
    mean = sum(minutes) / len(minutes)
    return mean, sqrt(sum((m - mean) ** 2 for m in minutes) / len(minutes))


def _status(sd: int) -> Status:
    if sd <= REGULAR_MAX_MINUTES:
        return "regular"
    if sd <= VARIABLE_MAX_MINUTES:
        return "variable"
    return "irregular"


def summarize_sleep_regularity(daily: list[dict[str, Any]]) -> SleepRegularitySummary:
    """Summarise ``health.get_daily_sleep_times`` output (7 days ending today, so the 7
    nights ending last night, oldest first)."""
    if len(daily) != WINDOW_NIGHTS:
        raise ValueError(f"expected {WINDOW_NIGHTS} nights ending last night, got {len(daily)}")
    nights = [
        SleepNight(date.fromisoformat(d["date"]), d["bed_time"], d["wake_time"]) for d in daily
    ]
    wake = _spread([n.wake_time for n in nights])
    # Without enough wake times nothing is judged, bedtimes included.
    bed = _spread([n.bed_time for n in nights]) if wake else None
    wake_sd = _half_up(wake[1]) if wake else None
    mean_wake = None
    if wake:
        clock = (_half_up(wake[0]) + _NOON) % _DAY_MINUTES
        mean_wake = f"{clock // 60:02d}:{clock % 60:02d}"
    return SleepRegularitySummary(
        nights=nights,
        nights_with_data=sum(1 for n in nights if n.wake_time is not None),
        wake_sd_minutes=wake_sd,
        bed_sd_minutes=_half_up(bed[1]) if bed else None,
        mean_wake_time=mean_wake,
        status=_status(wake_sd) if wake_sd is not None else None,
    )


async def load_sleep_regularity_summary(
    session: AsyncSession, user_id: int, today: date
) -> SleepRegularitySummary:
    """The summary for ``today``: the 7 snapshots ending today, whose sleep is the 7
    nights ending last night."""
    athlete_id = await athlete_id_for(session, user_id)
    daily = await health.get_daily_sleep_times(athlete_id, until=today, days=WINDOW_NIGHTS)
    return summarize_sleep_regularity(daily)
