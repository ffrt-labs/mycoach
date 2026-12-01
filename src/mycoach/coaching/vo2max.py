"""VO2max as the briefing shows it: 8 weekly means ending yesterday, and their trend (#200).

Garmin's estimate is off lab VO2max by about 5-8%, mostly a stable per-person bias,
and it only moves after qualifying activities. So a single reading is noise. The
weekly means and the 4-week change are computed here, rendered by code in the email,
and only interpreted by the LLM (``vo2max_summary``). Evidence:
docs/research/health-metrics.md.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.coaching.athlete import athlete_id_for

WEEKS = 8
WINDOW_DAYS = WEEKS * 7
WEEKS_PER_HALF = WEEKS // 2
MIN_WEEKS_PER_HALF = 2
"""A trend needs this many weeks with a reading in each 4-week half."""
STEADY_BAND = 1.0
"""ml/kg/min, one Garmin display unit: a 4-week change this size or smaller is noise."""

Trend = Literal["up", "down", "steady"]


@dataclass(frozen=True)
class Vo2maxWeek:
    start: date
    end: date
    value: float | None
    """The mean of the week's readings, one decimal; None when it had none."""

    @property
    def label(self) -> str:
        """The week's last day, e.g. "30 Nov"."""
        return f"{self.end.day} {self.end:%b}"


@dataclass(frozen=True)
class Vo2maxSummary:
    weeks: list[Vo2maxWeek]
    """8 consecutive 7-day weeks ending yesterday, oldest first."""
    latest: float | None
    """The most recent week's mean that has one."""
    last_reading_on: date | None
    recent_avg: float | None = None
    """Mean of the last 4 weeks' values; None (as are the fields below) unless each
    half has ``MIN_WEEKS_PER_HALF`` weeks with a value."""
    previous_avg: float | None = None
    """Mean of the 4 weeks before."""
    change: float | None = None
    """``recent_avg - previous_avg``."""
    trend: Trend | None = None
    """``steady`` when ``|change| <= STEADY_BAND``."""

    @property
    def has_data(self) -> bool:
        return self.latest is not None


def _round1(value: float) -> float:
    """One decimal, halves up (``round`` halves to even: 46.25 would read 46.2)."""
    return float(Decimal(repr(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _mean(values: list[float]) -> float:
    return _round1(sum(values) / len(values))


def summarize_vo2max(daily: list[dict[str, Any]]) -> Vo2maxSummary:
    """Summarise ``health.get_daily_vo2max`` output (56 days ending yesterday, oldest first).

    Every number is rounded to one decimal before the next is computed from it, so the
    email and the prompt show numbers that add up.
    """
    if len(daily) != WINDOW_DAYS:
        raise ValueError(f"expected {WINDOW_DAYS} days ending yesterday, got {len(daily)}")
    days = daily
    weeks = []
    for i in range(0, len(days), 7):
        chunk = days[i : i + 7]
        readings = [float(d["vo2_max"]) for d in chunk if d["vo2_max"] is not None]
        weeks.append(
            Vo2maxWeek(
                start=date.fromisoformat(chunk[0]["date"]),
                end=date.fromisoformat(chunk[-1]["date"]),
                value=_mean(readings) if readings else None,
            )
        )
    read_days = [d["date"] for d in days if d["vo2_max"] is not None]
    valued = [w.value for w in weeks if w.value is not None]
    summary = Vo2maxSummary(
        weeks=weeks,
        latest=valued[-1] if valued else None,
        last_reading_on=date.fromisoformat(read_days[-1]) if read_days else None,
    )
    previous = [w.value for w in weeks[:WEEKS_PER_HALF] if w.value is not None]
    recent = [w.value for w in weeks[WEEKS_PER_HALF:] if w.value is not None]
    if len(previous) < MIN_WEEKS_PER_HALF or len(recent) < MIN_WEEKS_PER_HALF:
        return summary
    recent_avg, previous_avg = _mean(recent), _mean(previous)
    change = _round1(recent_avg - previous_avg)
    trend: Trend = "steady" if abs(change) <= STEADY_BAND else "up" if change > 0 else "down"
    return replace(
        summary,
        recent_avg=recent_avg,
        previous_avg=previous_avg,
        change=change,
        trend=trend,
    )


async def load_vo2max_summary(session: AsyncSession, user_id: int, today: date) -> Vo2maxSummary:
    """The summary for the 56 days before ``today`` (yesterday back)."""
    athlete_id = await athlete_id_for(session, user_id)
    daily = await health.get_daily_vo2max(
        athlete_id, until=today - timedelta(days=1), days=WINDOW_DAYS
    )
    return summarize_vo2max(daily)
