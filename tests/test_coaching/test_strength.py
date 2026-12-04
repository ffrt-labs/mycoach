"""The Strength test summary on the Body page (ticket #207).

Per test: the latest value, when it was measured, the change since that test's previous
reading, and a due flag after 90 days without one. Grip is the best hand (Leong 2015).
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from mycoach.coaching.strength import summarize_strength

LONDON = ZoneInfo("Europe/London")
# Saturday 14 Nov 2026, 09:30 in London (GMT in November).
NOW = datetime(2026, 11, 14, 9, 30, tzinfo=UTC)


def _r(days_ago: float, **values: float) -> dict[str, Any]:
    at = datetime(2026, 11, 14, 7, 0) - timedelta(days=days_ago)
    row: dict[str, Any] = {
        "id": 1,
        "measured_at": str(at),
        "grip_left_kg": None,
        "grip_right_kg": None,
        "dead_hang_s": None,
        "carry_load_kg": None,
        "carry_duration_s": None,
        "note": None,
    }
    return row | values


def _summary(readings: list[dict[str, Any]]):  # type: ignore[no-untyped-def]
    return summarize_strength(readings, now=NOW, tz=LONDON)


def test_grip_is_the_best_hand_and_changes_against_the_previous_grip_reading() -> None:
    summary = _summary(
        [
            _r(2, grip_left_kg=44.0, grip_right_kg=47.5),
            _r(20, dead_hang_s=70.0),  # not a grip reading: never the baseline
            _r(40, grip_left_kg=45.0),
        ]
    )

    assert summary.grip.latest == 47.5
    assert summary.grip.change == 2.5
    assert summary.grip.when == "measured Thu (2 days ago)"


def test_a_test_never_recorded_is_due_with_no_value() -> None:
    summary = _summary([_r(3, dead_hang_s=65.0)])

    assert summary.grip.latest is None
    assert summary.grip.due
    assert summary.carry.due
    assert not summary.dead_hang.due


def test_a_test_is_due_at_90_days_not_at_89() -> None:
    assert _summary([_r(90, dead_hang_s=65.0)]).dead_hang.due
    assert not _summary([_r(89, dead_hang_s=65.0)]).dead_hang.due


def test_the_first_reading_of_a_test_has_no_change() -> None:
    summary = _summary([_r(1, dead_hang_s=65.0)])

    assert summary.dead_hang.latest == 65.0
    assert summary.dead_hang.change is None
    assert summary.dead_hang.when == "measured yesterday"


def test_the_carry_is_its_load_with_the_duration_it_was_held() -> None:
    summary = _summary(
        [
            _r(0, carry_load_kg=64.0, carry_duration_s=60.0),
            _r(30, carry_load_kg=60.0, carry_duration_s=75.0, grip_right_kg=46.0),
        ]
    )

    assert summary.carry.latest == 64.0
    assert summary.carry.duration_s == 60.0
    assert summary.carry.change == 4.0
    assert summary.carry.duration_change_s == -15.0
    assert summary.grip.latest == 46.0
    assert summary.grip.change is None


def test_the_order_of_the_readings_does_not_matter() -> None:
    summary = _summary([_r(40, dead_hang_s=50.0), _r(2, dead_hang_s=62.0)])

    assert summary.dead_hang.latest == 62.0
    assert summary.dead_hang.change == 12.0


def test_a_longer_carry_at_the_same_load_shows_as_a_duration_change() -> None:
    summary = _summary(
        [
            _r(0, carry_load_kg=64.0, carry_duration_s=90.0),
            _r(30, carry_load_kg=64.0, carry_duration_s=30.0),
        ]
    )

    assert summary.carry.change == 0.0
    assert summary.carry.duration_change_s == 60.0
    assert summary.dead_hang.duration_change_s is None
