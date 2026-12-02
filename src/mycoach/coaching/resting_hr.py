"""Resting HR as the briefing shows it: the 7-day avg ending yesterday, its trend against
the 7 days before, and today's reading against it (#201).

Resting HR is reliable from the wrist and predicts outcomes (RR 1.09 per +10 bpm), so
the average and trend are computed here, rendered by code in the email and only
interpreted by the LLM. The same average is the one baseline for "resting HR elevated"
(``RESTING_HR_ELEVATED_BPM``): the email, the prompt and the ramp-back extension read
it from this summary. Evidence: docs/research/health-metrics.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.coaching.athlete import athlete_id_for

WINDOW_DAYS = 7
MIN_READINGS = 4
"""An average needs this many days with a reading in its 7-day window."""
NEUTRAL_BAND_BPM = 1
"""A week-over-week change this size or smaller (either way) is noise."""
RESTING_HR_ELEVATED_BPM = 5
"""Today this far above the 7-day avg counts as elevated (the briefing's HRV cross-check)."""

Trend = Literal["up", "down", "neutral"]


@dataclass(frozen=True)
class RestingHrSummary:
    avg_7d: int | None
    """Mean of the 7 days ending yesterday, whole bpm (halves up); None with fewer
    than ``MIN_READINGS`` readings."""
    prev_avg_7d: int | None
    """The same for the 7 days before."""
    change: int | None
    """``avg_7d - prev_avg_7d`` in bpm; None unless both exist."""
    trend: Trend | None
    """``neutral`` when ``|change| <= NEUTRAL_BAND_BPM``. Up is worse: lower is better."""
    today: int | None
    elevated: bool
    """Today at least ``RESTING_HR_ELEVATED_BPM`` above ``avg_7d``. Missing data is no
    signal."""


def _mean(values: list[int | None]) -> int | None:
    known = [v for v in values if v is not None]
    if len(known) < MIN_READINGS:
        return None
    # Half up (``round`` halves to even); resting HR is positive, so floor(x + 0.5).
    return int(sum(known) / len(known) + 0.5)


def summarize_resting_hr(daily: list[dict[str, Any]], today: int | None) -> RestingHrSummary:
    """Summarise ``health.get_daily_resting_hr`` output (14 days ending yesterday, oldest
    first) and today's reading."""
    if len(daily) != 2 * WINDOW_DAYS:
        raise ValueError(f"expected {2 * WINDOW_DAYS} days ending yesterday, got {len(daily)}")
    values = [d["resting_hr"] for d in daily]
    avg, prev = _mean(values[WINDOW_DAYS:]), _mean(values[:WINDOW_DAYS])
    change = avg - prev if avg is not None and prev is not None else None
    trend: Trend | None = None
    if change is not None:
        trend = "neutral" if abs(change) <= NEUTRAL_BAND_BPM else "up" if change > 0 else "down"
    return RestingHrSummary(
        avg_7d=avg,
        prev_avg_7d=prev,
        change=change,
        trend=trend,
        today=today,
        elevated=today is not None and avg is not None and today >= avg + RESTING_HR_ELEVATED_BPM,
    )


async def load_resting_hr_summary(
    session: AsyncSession, user_id: int, today: date
) -> RestingHrSummary:
    """The summary for ``today``: the 14 days before it, and its own reading (the lowest
    across sources, like every other day)."""
    athlete_id = await athlete_id_for(session, user_id)
    daily = await health.get_daily_resting_hr(athlete_id, until=today, days=2 * WINDOW_DAYS + 1)
    return summarize_resting_hr(daily[:-1], today=daily[-1]["resting_hr"])
