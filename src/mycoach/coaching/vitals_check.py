"""Today's Vitals check: what last night's readings were, and whether to ask (#319).

Applies the rules of ``coaching/vitals.py`` to the stored nights, the Life context and
yesterday's activities. It only decides what to say: it never logs an illness, changes a
session or extends a ramp-back. The email and the dashboard render it, and the coach reads
its flags. Evidence: docs/research/health-metrics.md section 7.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.coaching.athlete import athlete_id_for
from mycoach.coaching.life_context import (
    RAMP_BACK_MAX_DAYS,
    Episode,
    episodes_between,
    ramp_back_on,
    travel_on,
)
from mycoach.coaching.vitals import (
    BASELINE_NIGHTS,
    Night,
    VitalsAssessment,
    assess,
    is_hard_session,
    mornings_asked,
)
from mycoach.models.life_context import EpisodeKind

LIMIT_LOOKBACK_NIGHTS = 14
"""How far back the two-morning limit looks for the question already having been asked."""


class PossibleCause(StrEnum):
    """What else on record could explain the readings; it never silences the question."""

    TRAVEL = "travel"
    HARD_SESSION = "hard_session"


@dataclass(frozen=True)
class VitalsCheck:
    night: Night
    assessment: VitalsAssessment
    asks: bool
    """Ask "Feeling ill?" this morning."""
    causes: tuple[PossibleCause, ...] = ()
    ill: bool = False
    """An illness is already logged for today."""
    ramping_back: bool = False


def _silenced(episodes: Sequence[Episode], day: date) -> tuple[bool, bool]:
    """Whether ``day`` is ill, and whether it is in a ramp-back."""
    ill = any(e.kind == EpisodeKind.ILLNESS and e.covers(day, day) for e in episodes)
    return ill, ramp_back_on(episodes, day) is not None


def check_vitals(
    nights: Sequence[Night],
    today: date,
    *,
    episodes: Sequence[Episode] = (),
    hard_session_yesterday: bool = False,
) -> VitalsCheck | None:
    """The check for ``today``, or None without a snapshot for last night.

    Whether earlier mornings asked is worked out again from the same nights, so a
    regenerated briefing gives the same answer and nothing has to be stored.
    """
    by_day = {n.day: n for n in nights if n.day <= today}
    if today not in by_day:
        return None
    since = today - timedelta(days=LIMIT_LOOKBACK_NIGHTS)
    assessments = [a for a in assess(by_day.values()) if a.day >= since]
    silenced = frozenset(a.day for a in assessments if any(_silenced(episodes, a.day)))
    ill, ramping_back = _silenced(episodes, today)
    causes = []
    if travel_on(episodes, today, today=today) is not None:
        causes.append(PossibleCause.TRAVEL)
    if hard_session_yesterday:
        causes.append(PossibleCause.HARD_SESSION)
    return VitalsCheck(
        night=by_day[today],
        assessment=assessments[-1],
        asks=today in mornings_asked(assessments, silenced),
        causes=tuple(causes),
        ill=ill,
        ramping_back=ramping_back,
    )


async def load_vitals_check(session: AsyncSession, user_id: int, today: date) -> VitalsCheck | None:
    athlete_id = await athlete_id_for(session, user_id)
    first = today - timedelta(days=LIMIT_LOOKBACK_NIGHTS + BASELINE_NIGHTS)
    snapshots = await health.list_snapshots(
        athlete_id, first, until=today + timedelta(days=1), newest_first=False
    )
    nights = [
        Night(
            day=date.fromisoformat(s["snapshot_date"]),
            resting_hr=s["resting_hr"],
            hrv_ms=s["hrv_last_night_ms"],
            hrv_low_upper=s["hrv_baseline_low_upper"],
            breathing=s["sleep_respiration_avg"],
        )
        for s in snapshots
        if s["data_source"] == "garmin"
    ]
    yesterday = today - timedelta(days=1)
    monday = yesterday - timedelta(days=yesterday.weekday())
    activities = await health.get_activity_facts(athlete_id, monday)
    episodes = await episodes_between(
        session,
        user_id,
        today - timedelta(days=LIMIT_LOOKBACK_NIGHTS + RAMP_BACK_MAX_DAYS + 1),
        today,
    )
    return check_vitals(
        nights,
        today,
        episodes=episodes,
        hard_session_yesterday=any(
            a["start_date"] == yesterday and is_hard_session(a) for a in activities
        ),
    )
