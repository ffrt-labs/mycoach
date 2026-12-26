"""Weekly strength minutes as the recap shows them (#320).

The full time of the week's gym activities, rest included, next to the 4-week average and
a floor. A watch-only strength session counts here though it never counts toward
Completion (ADR 0005): the floor is about time spent, not a planned session. The numbers
are computed here and rendered by code in the email; the LLM only acts on the flag.
Evidence: docs/research/health-metrics.md section 8.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mycoach.coaching.context import get_activities_for_week
from mycoach.coaching.life_context import Episode, episodes_between
from mycoach.coaching.substitution import is_resistance_work

STRENGTH_FLOOR_MINUTES = 30
"""The low end of the 30-60 min a week with the lowest mortality (Momma 2022). A floor,
not a goal: more is neither praised nor discouraged."""
AVERAGE_WEEKS = 4
"""Weeks in the average, the recapped one included."""


@dataclass(frozen=True)
class StrengthWeek:
    start: date
    minutes: int
    sessions: int
    """Gym activities, the ones without a duration included."""
    without_duration: int


@dataclass(frozen=True)
class StrengthMinutesSummary:
    weeks: tuple[StrengthWeek, ...]
    """``AVERAGE_WEEKS`` consecutive Mon-Sun weeks ending with the recapped one."""
    excused: bool
    """An illness or a trip touched the recapped week or the one before."""

    @property
    def week(self) -> StrengthWeek:
        return self.weeks[-1]

    @property
    def average(self) -> int:
        """Mean minutes a week, a week without strength counting as 0 (halves up)."""
        return int(sum(w.minutes for w in self.weeks) / len(self.weeks) + 0.5)

    @property
    def has_data(self) -> bool:
        return any(w.sessions for w in self.weeks)

    @property
    def below_floor(self) -> bool | None:
        """Two weeks running under the floor with nothing to excuse them: the coach's
        trigger. None when a session without a duration could have reached it."""
        if self.excused:
            return False
        last_two = self.weeks[-2:]
        if any(w.minutes >= STRENGTH_FLOOR_MINUTES for w in last_two):
            return False
        return None if any(w.without_duration for w in last_two) else True


def _week(start: date, activities: Sequence[Mapping[str, Any]]) -> StrengthWeek:
    gym = [a for a in activities if is_resistance_work(a)]
    known = [a["duration_minutes"] for a in gym if a.get("duration_minutes") is not None]
    return StrengthWeek(
        start=start,
        minutes=sum(known),
        sessions=len(gym),
        without_duration=len(gym) - len(known),
    )


def summarize_strength_minutes(
    activities_by_week: Sequence[tuple[date, Sequence[Mapping[str, Any]]]],
    episodes: Sequence[Episode],
) -> StrengthMinutesSummary:
    """``activities_by_week`` is every week of the average, oldest first; ``episodes`` are
    the ones touching its last two weeks."""
    return StrengthMinutesSummary(
        weeks=tuple(_week(start, found) for start, found in activities_by_week),
        excused=bool(episodes),
    )


async def load_strength_minutes(
    session: AsyncSession, user_id: int, week_start: date
) -> StrengthMinutesSummary:
    """The summary for the Mon-Sun week starting ``week_start``."""
    starts = [week_start - timedelta(days=7 * i) for i in range(AVERAGE_WEEKS - 1, -1, -1)]
    return summarize_strength_minutes(
        [(s, await get_activities_for_week(session, user_id, s)) for s in starts],
        await episodes_between(
            session, user_id, week_start - timedelta(days=7), week_start + timedelta(days=6)
        ),
    )
