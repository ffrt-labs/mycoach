"""The rule that decides whether a day's health data can support a briefing.

Lives in its own module rather than inside the scheduler job that first needed
it, because three callers have to agree on the answer: the retry loop, the
manual generate endpoint, and the dashboard button that offers the manual
endpoint. When the rule lived in the job, the manual path bypassed it — for six
days the dashboard invited the user to press a button that would have produced a
briefing from a snapshot carrying nothing but a display name.

It also holds the recovery flags Coaching principles v2 read (#296): ``poor_night``
here, ``low_hrv_streak`` in ``hrv.py``, gathered into ``RecoveryFlags`` for the
daily briefing and post-workout prompts. Evidence: docs/research/daily-blueprint.md
sections 2.2 and 2.3.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.coaching import hrv
from mycoach.coaching.athlete import athlete_id_for

POOR_NIGHT_MAX_SLEEP_H = 6
"""A night of this many hours of Garmin sleep or less is a poor night. Study-derived:
the <=6 h exposure in Craven 2022 (Sports Med), which cut exercise performance by
7.56% on average."""

# The fields that make a briefing about recovery rather than about nothing —
# sleep, HRV, and Body Battery. A snapshot can carry *some* content (resting HR,
# steps) while holding none of these, which is not "no data" but is still
# nothing to coach from.
RECOVERY_FIELDS = (
    "sleep_duration_minutes",
    "sleep_score",
    "hrv_last_night_ms",
    "hrv_7day_avg",
    "hrv_status_text",
    "body_battery_morning",
)


def missing_recovery_data(health_today: dict[str, Any]) -> str | None:
    """Why today's health data cannot support a briefing, or None if it can.

    Returns a sentence naming what is absent, so every caller reports the same
    reason: the run's ``skip_reason``, the 422 body, and the dashboard banner.
    """
    if any(health_today.get(field) is not None for field in RECOVERY_FIELDS):
        return None
    if not health_today:
        return "no Garmin health snapshot for today — nothing to base a briefing on"
    return (
        "today's Garmin health snapshot carries no sleep, HRV, or Body Battery "
        "data — nothing to base a briefing on"
    )


def poor_night(snapshot: Mapping[str, Any]) -> bool | None:
    """Whether last night's Garmin sleep was ``POOR_NIGHT_MAX_SLEEP_H`` or less.

    None when the snapshot has no sleep duration: no flag, nothing inferred. Sleep
    score and awake time are not read: the score is a proprietary composite (tier 3).
    Garmin tends to overestimate sleep, so a missed flag leaves the plan unchanged.
    """
    minutes = snapshot.get("sleep_duration_minutes")
    if minutes is None:
        return None
    return bool(minutes <= POOR_NIGHT_MAX_SLEEP_H * 60)


@dataclass(frozen=True)
class RecoveryFlags:
    """A day's recovery flags, computed by code for the coach (#296).

    Each is True (set), False (checked, not set) or None (missing data: not set,
    nothing inferred). ``hrv_below_band`` is the 7-day average under Garmin's
    baseline band, the condition under which the poor-night principle allows a skip.
    """

    poor_night: bool | None = None
    sleep_minutes: int | None = None
    low_hrv_streak: bool | None = None
    hrv_below_band: bool | None = None


def recovery_flags(
    day: Mapping[str, Any], previous: Iterable[Mapping[str, Any]], on: date
) -> RecoveryFlags:
    """The flags for the day ``on``: its snapshot ``day`` and the snapshots before it
    (``get_health_trends``, each with its ``snapshot_date``)."""
    nights = [*previous, {**day, "snapshot_date": str(on)}] if day else list(previous)
    avg, low = day.get("hrv_7day_avg"), day.get("hrv_baseline_low")
    return RecoveryFlags(
        poor_night=poor_night(day),
        sleep_minutes=day.get("sleep_duration_minutes"),
        low_hrv_streak=hrv.low_hrv_streak(nights, on),
        hrv_below_band=None if avg is None or low is None else bool(avg < low),
    )


async def load_recovery_flags(
    session: AsyncSession, user_id: int, day: Mapping[str, Any], on: date
) -> RecoveryFlags:
    """The flags for the day ``on`` (its snapshot ``day``), fetching the nights before it
    the streak reads: ``LOW_HRV_STREAK_DAYS`` nights in all, the day's included."""
    previous = await health.get_health_trends(
        await athlete_id_for(session, user_id), hrv.LOW_HRV_STREAK_DAYS - 1, today=on
    )
    return recovery_flags(day, previous, on)
