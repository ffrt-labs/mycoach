"""Weekly Zone 2 minutes as the briefing shows them (#203).

Zone 2 time in the current Mon-Sun week to date against a weekly target, last full
week's total next to it (on a Monday the week to date is near 0), and the week's
minutes in the other bands. Every sport counts; an activity without usable HR zone
data adds nothing and is counted as such. Zones are Garmin's, as the Health-data API
returns them (``zone_minutes``).

The numbers are computed here and rendered by code in the email; the LLM only
interprets them (``zone2_summary``). Evidence: docs/research/health-metrics.md section 6.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mycoach.coaching.context import get_activities_for_week
from mycoach.coaching.substitution import ZONE_BANDS


@dataclass(frozen=True)
class Zone2Summary:
    target: int
    """Weekly Zone 2 target in minutes (``settings.zone2_weekly_target_minutes``)."""
    week_start: date
    """Monday of the current week."""
    days_elapsed: int
    """Days of the week so far, today included: 1 on Monday, 7 on Sunday."""
    this_week_minutes: int
    """Zone 2 minutes from Monday up to today."""
    last_week_minutes: int
    """Zone 2 minutes over the previous Mon-Sun."""
    bands: dict[str, int]
    """This week's minutes per band (Z1, Z2, Z3, Z4–5)."""
    with_zone_data: int
    """This week's activities with usable HR zone data."""
    without_zone_data: int
    """This week's activities without usable HR zone data: they add nothing."""
    last_week_with_zone_data: int
    """Last week's activities with usable HR zone data."""

    @property
    def target_met(self) -> bool:
        return self.this_week_minutes >= self.target

    @property
    def minutes_to_go(self) -> int:
        """Zone 2 minutes still short of the target this week; 0 once it is met."""
        return max(0, self.target - self.this_week_minutes)

    @property
    def fill_pct(self) -> int:
        """This week's Zone 2 as a share of the target, capped at 100."""
        if self.target_met:
            return 100
        return min(100, round(self.this_week_minutes * 100 / self.target))

    @property
    def other_bands(self) -> dict[str, int]:
        """This week's minutes in the bands with no target: all but Z2."""
        return {band: m for band, m in self.bands.items() if band != "Z2"}

    @property
    def has_data(self) -> bool:
        """Either week has an activity with zone data: otherwise the block is hidden."""
        return self.with_zone_data > 0 or self.last_week_with_zone_data > 0


def _start_day(activity: dict[str, Any]) -> date | None:
    start = activity.get("start_time")
    if not start:
        return None
    try:
        return datetime.fromisoformat(str(start)).date()
    except ValueError:
        return None


def _started_between(
    activities: Sequence[dict[str, Any]], first: date, last: date
) -> list[dict[str, Any]]:
    out = []
    for a in activities:
        day = _start_day(a)
        if day is not None and first <= day <= last:
            out.append(a)
    return out


def _tally(activities: Sequence[dict[str, Any]]) -> tuple[dict[int, float], int, int]:
    """Minutes per zone summed over ``activities``, and how many had / lacked zone data."""
    totals: dict[int, float] = {}
    with_data = without = 0
    for a in activities:
        minutes: Mapping[int, float] = a.get("zone_minutes") or {}
        if sum(minutes.values()) <= 0:
            without += 1
            continue
        with_data += 1
        for zone, m in minutes.items():
            totals[zone] = totals.get(zone, 0.0) + m
    return totals, with_data, without


def summarize_zone2(
    *,
    this_week: Sequence[dict[str, Any]],
    last_week: Sequence[dict[str, Any]],
    today: date,
    target: int,
) -> Zone2Summary:
    """Summarise the activities of the current week and the previous one.

    Only activities starting from this Monday up to ``today`` count toward this week,
    and only those in the previous Mon-Sun toward last week, whatever the lists hold.
    """
    monday = today - timedelta(days=today.weekday())
    prev_monday = monday - timedelta(days=7)
    this_week_zones, with_data, without = _tally(_started_between(this_week, monday, today))
    last_week_zones, last_with_data, _ = _tally(
        _started_between(last_week, prev_monday, monday - timedelta(days=1))
    )
    bands = {
        label: round(sum(this_week_zones.get(z, 0.0) for z in zones)) for label, zones in ZONE_BANDS
    }
    return Zone2Summary(
        target=target,
        week_start=monday,
        days_elapsed=today.weekday() + 1,
        this_week_minutes=bands["Z2"],
        last_week_minutes=round(last_week_zones.get(2, 0.0)),
        bands=bands,
        with_zone_data=with_data,
        without_zone_data=without,
        last_week_with_zone_data=last_with_data,
    )


async def load_zone2_summary(
    session: AsyncSession, user_id: int, today: date, target: int
) -> Zone2Summary:
    """The summary for ``today``'s Mon-Sun week to date and the week before it."""
    monday = today - timedelta(days=today.weekday())
    return summarize_zone2(
        this_week=await get_activities_for_week(session, user_id, monday),
        last_week=await get_activities_for_week(session, user_id, monday - timedelta(days=7)),
        today=today,
        target=target,
    )
