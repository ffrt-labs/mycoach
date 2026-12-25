"""The Vitals check: last night's overnight readings against the athlete's own baseline.

Nothing in the briefing uses it yet (#319). ``mycoach.tools.replay_vitals`` replays these
rules over saved history so the thresholds can be judged first (#317). They are
conventions unless noted; evidence: docs/research/health-metrics.md section 7.

Pure functions: a missing reading or baseline is None, never "not off".
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from statistics import fmean, stdev
from typing import Any

from mycoach.coaching.hrv import below_low
from mycoach.coaching.resting_hr import WINDOW_DAYS, summarize_resting_hr
from mycoach.coaching.substitution import classify_activity_intent
from mycoach.models.plan import SessionIntent

BASELINE_NIGHTS = 28
"""Nights in the breathing rate and skin temperature baseline."""
MIN_BASELINE_READINGS = 14
"""A baseline needs this many readings among its nights."""
OFF_SDS = 2.0
"""Off is more than this many baseline SDs above the baseline mean."""
BREATHING_MIN_RISE = 1.0
"""Breaths/min: and at least this far above it. About 2 SDs at the average within-person
night-to-night SD of 0.51 (Miller 2020)."""
MIN_VITALS_OFF = 2
"""Vitals off on the same night before the check asks."""
MAX_ASKS_IN_A_ROW = 2
"""Mornings running it may ask, until a night with fewer than ``MIN_VITALS_OFF`` off."""

HARD_SESSION_MIN_MINUTES = 20
LONG_SESSION_MIN_MINUTES = 90


class Vital(StrEnum):
    RESTING_HR = "resting_hr"
    HRV = "hrv"
    BREATHING = "breathing"
    SKIN_TEMP = "skin_temp"


LEADING_VITALS = frozenset({Vital.RESTING_HR, Vital.BREATHING})
"""At least one of these has to be among the vitals off."""


@dataclass(frozen=True)
class Night:
    """One night's readings, under the date of the morning it ended."""

    day: date
    resting_hr: int | None = None
    hrv_ms: float | None = None
    hrv_low_upper: float | None = None
    """Garmin's Low threshold for the day (``hrv_baseline_low_upper``)."""
    breathing: float | None = None
    """The sleeping rate, never the waking average."""
    skin_temp: float | None = None


@dataclass(frozen=True)
class Baseline:
    mean: float
    sd: float
    readings: int


@dataclass(frozen=True)
class VitalsAssessment:
    day: date
    off: Mapping[Vital, bool | None]
    """Per vital; None when it has no reading or no baseline."""
    baselines: Mapping[Vital, Baseline]
    """The baselines breathing rate and skin temperature were read against."""
    resting_hr_avg: int | None

    @property
    def vitals_off(self) -> tuple[Vital, ...]:
        return tuple(v for v in Vital if self.off[v])

    @property
    def has_signal(self) -> bool:
        """Enough vitals off together to ask, before looking at what could explain it."""
        off = self.vitals_off
        return len(off) >= MIN_VITALS_OFF and not LEADING_VITALS.isdisjoint(off)

    @property
    def could_signal(self) -> bool:
        """Whether enough vitals could be read for the check to ask at all."""
        read = {v for v in Vital if self.off[v] is not None}
        return len(read) >= MIN_VITALS_OFF and not LEADING_VITALS.isdisjoint(read)

    @property
    def clears(self) -> bool:
        """A night read well enough to know that fewer than ``MIN_VITALS_OFF`` are off."""
        return self.could_signal and len(self.vitals_off) < MIN_VITALS_OFF


def baseline_for(
    by_day: Mapping[date, float | None], day: date, *, gap_nights: int = 0
) -> Baseline | None:
    """The ``BASELINE_NIGHTS`` nights ending the night before ``day``, or ``gap_nights``
    earlier; None with too few readings."""
    last = day - timedelta(days=1 + gap_nights)
    values = [
        v for i in range(BASELINE_NIGHTS) if (v := by_day.get(last - timedelta(days=i))) is not None
    ]
    if len(values) < MIN_BASELINE_READINGS:
        return None
    return Baseline(mean=fmean(values), sd=stdev(values), readings=len(values))


def _above(value: float | None, baseline: Baseline | None, min_rise: float) -> bool | None:
    if value is None or baseline is None:
        return None
    rise = value - baseline.mean
    return rise > OFF_SDS * baseline.sd and rise >= min_rise


def assess(
    nights: Iterable[Night], *, gap_nights: int = 0, skin_temp_min_rise: float = 0.0
) -> list[VitalsAssessment]:
    """Every night against its own baseline, oldest first.

    ``gap_nights`` leaves the most recent nights out of the breathing and skin temperature
    baselines. Resting HR and HRV keep their existing rules either way.
    """
    by_day = {n.day: n for n in nights}
    breathing = {d: n.breathing for d, n in by_day.items()}
    skin = {d: n.skin_temp for d, n in by_day.items()}
    out = []
    for day in sorted(by_day):
        night = by_day[day]
        before = [day - timedelta(days=i) for i in range(2 * WINDOW_DAYS, 0, -1)]
        resting = summarize_resting_hr(
            [{"resting_hr": by_day[d].resting_hr if d in by_day else None} for d in before],
            night.resting_hr,
        )
        found = {
            Vital.BREATHING: baseline_for(breathing, day, gap_nights=gap_nights),
            Vital.SKIN_TEMP: baseline_for(skin, day, gap_nights=gap_nights),
        }
        unread = night.resting_hr is None or resting.avg_7d is None
        out.append(
            VitalsAssessment(
                day=day,
                off={
                    Vital.RESTING_HR: None if unread else resting.elevated,
                    Vital.HRV: below_low(
                        {
                            "hrv_last_night_ms": night.hrv_ms,
                            "hrv_baseline_low_upper": night.hrv_low_upper,
                        }
                    ),
                    Vital.BREATHING: _above(
                        night.breathing, found[Vital.BREATHING], BREATHING_MIN_RISE
                    ),
                    Vital.SKIN_TEMP: _above(
                        night.skin_temp, found[Vital.SKIN_TEMP], skin_temp_min_rise
                    ),
                },
                baselines={v: b for v, b in found.items() if b is not None},
                resting_hr_avg=resting.avg_7d,
            )
        )
    return out


def mornings_asked(
    assessments: Sequence[VitalsAssessment], silenced: frozenset[date] = frozenset()
) -> set[date]:
    """The mornings the question is asked: at most ``MAX_ASKS_IN_A_ROW`` until a night
    clears. ``silenced`` days (ill, or ramping back) never ask. A night that couldn't be
    read doesn't clear anything."""
    asked: set[date] = set()
    run = 0
    for a in assessments:
        if a.clears:
            run = 0
        elif a.has_signal and a.day not in silenced and run < MAX_ASKS_IN_A_ROW:
            asked.add(a.day)
            run += 1
    return asked


def is_hard_session(activity: Mapping[str, Any]) -> bool:
    """Whether an activity could itself explain the next night's readings. It only adds a
    possible cause to the question; planning and Completion don't read it."""
    minutes = activity.get("duration_minutes")
    if minutes is None or minutes < HARD_SESSION_MIN_MINUTES:
        return False
    if minutes >= LONG_SESSION_MIN_MINUTES or activity.get("has_performed_sets"):
        return True
    return classify_activity_intent(activity) in (
        SessionIntent.INTERVALS,
        SessionIntent.THRESHOLD,
    )
