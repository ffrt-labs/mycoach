"""The Vitals check rules (#317): which vitals are off, and when it may ask."""

from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import pytest

from mycoach.coaching.vitals import (
    MIN_BASELINE_READINGS,
    Night,
    Vital,
    VitalsAssessment,
    assess,
    baseline_for,
    is_hard_session,
    mornings_asked,
)

DAY = date(2026, 12, 1)


def _night(day: date, **changes: Any) -> Night:
    # Breathing and skin temperature alternate by a little, so the SD isn't zero.
    wobble = 0.2 if day.toordinal() % 2 else -0.2
    usual = Night(
        day=day,
        resting_hr=50,
        hrv_ms=60,
        hrv_low_upper=45,
        breathing=14 + wobble,
        skin_temp=wobble,
    )
    return replace(usual, **changes)


def _history(days: int = 40, **last: Any) -> list[Night]:
    return [_night(DAY - timedelta(days=i)) for i in range(days, 0, -1)] + [_night(DAY, **last)]


def _last(nights: list[Night], **kwargs: Any) -> VitalsAssessment:
    return assess(nights, **kwargs)[-1]


def test_a_usual_night_has_nothing_off() -> None:
    found = _last(_history())
    assert set(found.off.values()) == {False}
    assert not found.has_signal
    assert found.clears


@pytest.mark.parametrize(
    ("vital", "at_the_edge", "off"),
    [
        (Vital.RESTING_HR, {"resting_hr": 54}, {"resting_hr": 55}),
        (Vital.HRV, {"hrv_ms": 45}, {"hrv_ms": 44.9}),
        # 2 SDs is about 0.4 here, so the 1 breath/min minimum decides.
        (Vital.BREATHING, {"breathing": 14.9}, {"breathing": 15.1}),
        (Vital.SKIN_TEMP, {"skin_temp": 0.3}, {"skin_temp": 0.6}),
    ],
)
def test_each_vital_is_off_past_its_threshold(
    vital: Vital, at_the_edge: dict[str, float], off: dict[str, float]
) -> None:
    assert _last(_history(**at_the_edge)).vitals_off == ()
    assert _last(_history(**off)).vitals_off == (vital,)


def test_breathing_has_to_clear_two_sds_when_nights_vary_a_lot() -> None:
    nights = [
        replace(n, breathing=14 + (1.5 if n.day.toordinal() % 2 else -1.5)) for n in _history()
    ]
    nights[-1] = replace(nights[-1], breathing=16.5)  # +2.5, under 2 SDs (about 3)
    assert _last(nights).off[Vital.BREATHING] is False


def test_only_the_direction_linked_to_illness_counts() -> None:
    found = _last(_history(resting_hr=40, hrv_ms=120, breathing=10, skin_temp=-3))
    assert found.vitals_off == ()


def test_the_skin_temperature_minimum_rise_applies() -> None:
    nights = _history(skin_temp=0.6)
    assert _last(nights, skin_temp_min_rise=0.5).off[Vital.SKIN_TEMP] is True
    assert _last(nights, skin_temp_min_rise=0.7).off[Vital.SKIN_TEMP] is False


def test_missing_readings_and_baselines_are_unknown_not_fine() -> None:
    found = _last(_history(resting_hr=None, hrv_low_upper=None, breathing=None, skin_temp=None))
    assert set(found.off.values()) == {None}
    assert not found.could_signal
    assert not found.clears


def test_a_baseline_needs_enough_readings_and_never_includes_the_night_itself() -> None:
    values: dict[date, float | None] = {
        DAY - timedelta(days=i): 14.0 for i in range(1, MIN_BASELINE_READINGS)
    }
    values[DAY] = 99.0
    assert baseline_for(values, DAY) is None
    values[DAY - timedelta(days=MIN_BASELINE_READINGS)] = 14.0
    found = baseline_for(values, DAY)
    assert found is not None
    assert (found.mean, found.readings) == (14.0, MIN_BASELINE_READINGS)


def test_a_gap_keeps_a_slow_build_up_out_of_the_baseline() -> None:
    nights = _history(breathing=15.2)
    for i in range(1, 8):  # already up all week
        nights[-1 - i] = replace(nights[-1 - i], breathing=15.2)
    assert _last(nights).off[Vital.BREATHING] is False
    assert _last(nights, gap_nights=7).off[Vital.BREATHING] is True


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"resting_hr": 60}, False),
        ({"resting_hr": 60, "hrv_ms": 40}, True),
        ({"breathing": 17, "skin_temp": 1}, True),
        ({"hrv_ms": 40, "skin_temp": 1}, False),  # neither resting HR nor breathing
    ],
)
def test_the_signal_needs_two_vitals_with_resting_hr_or_breathing(
    changes: dict[str, float], expected: bool
) -> None:
    assert _last(_history(**changes)).has_signal is expected


OFF = {"resting_hr": 70, "hrv_ms": 30}


def _run(*nights: dict[str, Any]) -> list[VitalsAssessment]:
    before = [_night(DAY - timedelta(days=i)) for i in range(20, 0, -1)]
    run = [_night(DAY + timedelta(days=i), **changes) for i, changes in enumerate(nights)]
    return assess(before + run)


def _days(*offsets: int) -> set[date]:
    return {DAY + timedelta(days=i) for i in offsets}


def test_it_asks_on_two_mornings_and_again_after_a_night_that_clears() -> None:
    assert mornings_asked(_run(OFF, OFF, OFF, {}, OFF)) == _days(0, 1, 4)


def test_an_unread_night_does_not_clear_the_limit() -> None:
    unread = {"resting_hr": None, "hrv_ms": None, "breathing": None, "skin_temp": None}
    assert mornings_asked(_run(OFF, OFF, unread, OFF)) == _days(0, 1)


def test_two_off_without_a_leading_vital_neither_asks_nor_clears() -> None:
    assert mornings_asked(_run(OFF, OFF, {"hrv_ms": 30, "skin_temp": 2}, OFF)) == _days(0, 1)


def test_silenced_mornings_are_never_asked() -> None:
    assert mornings_asked(_run(OFF, OFF), frozenset(_days(0))) == _days(1)


@pytest.mark.parametrize(
    ("activity", "hard"),
    [
        ({"duration_minutes": 30, "zone_minutes": {5: 10, 2: 20}}, True),  # intervals
        ({"duration_minutes": 30, "zone_minutes": {3: 20, 2: 10}}, True),  # threshold
        ({"duration_minutes": 60, "zone_minutes": {2: 55, 1: 5}}, False),
        ({"duration_minutes": 90, "zone_minutes": {2: 90}}, True),
        ({"duration_minutes": 45, "sport": "gym", "has_performed_sets": True}, True),
        ({"duration_minutes": 45, "sport": "gym", "has_performed_sets": False}, False),
        ({"duration_minutes": 19, "zone_minutes": {5: 19}}, False),
        ({"duration_minutes": None, "zone_minutes": {5: 30}}, False),
    ],
)
def test_hard_session(activity: dict[str, Any], hard: bool) -> None:
    assert is_hard_session(activity) is hard
