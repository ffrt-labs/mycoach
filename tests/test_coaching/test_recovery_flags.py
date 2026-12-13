"""The recovery flags code computes for Coaching principles v2 (#296).

``poor_night`` (6 h or less of Garmin sleep, Craven 2022) and ``low_hrv_streak``
(HRV below Garmin's Low threshold for 3 nights running). Missing data never sets a
flag: the coach is told it can't tell, and infers nothing.
"""

from datetime import date, timedelta

from mycoach.coaching.hrv import LOW_HRV_STREAK_DAYS, low_hrv_streak
from mycoach.coaching.recovery_data import POOR_NIGHT_MAX_SLEEP_H, poor_night


def test_a_poor_night_is_six_hours_of_sleep_or_less() -> None:
    assert POOR_NIGHT_MAX_SLEEP_H == 6
    assert poor_night({"sleep_duration_minutes": 360}) is True
    assert poor_night({"sleep_duration_minutes": 290}) is True
    assert poor_night({"sleep_duration_minutes": 361}) is False
    assert poor_night({"sleep_duration_minutes": 480}) is False


def test_no_sleep_duration_is_no_flag() -> None:
    assert poor_night({}) is None
    assert poor_night({"sleep_duration_minutes": None, "sleep_score": 30}) is None


def test_sleep_score_and_awake_time_are_not_triggers() -> None:
    """Garmin's sleep score is a proprietary composite (tier 3)."""
    assert poor_night({"sleep_duration_minutes": 450, "sleep_score": 35}) is False
    assert poor_night({"sleep_duration_minutes": 450, "sleep_awake_minutes": 120}) is False


TODAY = date(2026, 12, 10)


def _night(days_ago: int, hrv: float | None, low_upper: float | None = 40.0) -> dict:
    """A snapshot as the health queries return it: ``snapshot_date`` as a string."""
    snapshot: dict = {"snapshot_date": str(TODAY - timedelta(days=days_ago))}
    if hrv is not None:
        snapshot["hrv_last_night_ms"] = hrv
    if low_upper is not None:
        snapshot["hrv_baseline_low_upper"] = low_upper
    return snapshot


def test_three_nights_running_below_the_low_threshold_is_a_streak() -> None:
    assert LOW_HRV_STREAK_DAYS == 3
    nights = [_night(0, 35), _night(1, 38), _night(2, 39.5)]

    assert low_hrv_streak(nights, TODAY) is True


def test_two_nights_below_is_not_a_streak() -> None:
    nights = [_night(0, 35), _night(1, 38), _night(2, 44), _night(3, 30)]

    assert low_hrv_streak(nights, TODAY) is False


def test_a_night_at_the_threshold_breaks_the_streak() -> None:
    """Garmin's Low is below ``lowUpper``."""
    assert low_hrv_streak([_night(0, 35), _night(1, 40), _night(2, 30)], TODAY) is False


def test_each_night_is_read_against_its_own_threshold() -> None:
    nights = [_night(0, 41, low_upper=42), _night(1, 41, low_upper=43), _night(2, 41, low_upper=40)]

    assert low_hrv_streak(nights, TODAY) is False


def test_the_order_of_the_snapshots_does_not_matter() -> None:
    assert low_hrv_streak([_night(2, 30), _night(0, 30), _night(1, 30)], TODAY) is True


def test_a_missing_night_is_no_flag() -> None:
    """Two low nights and a gap: the streak can't be told, so nothing is inferred."""
    assert low_hrv_streak([_night(0, 35), _night(2, 35)], TODAY) is None
    assert low_hrv_streak([_night(0, 35), _night(1, None), _night(2, 35)], TODAY) is None
    no_threshold = _night(1, 35, low_upper=None)
    assert low_hrv_streak([_night(0, 35), no_threshold, _night(2, 35)], TODAY) is None
    assert low_hrv_streak([], TODAY) is None


def test_one_night_above_settles_it_even_with_gaps() -> None:
    assert low_hrv_streak([_night(0, 50)], TODAY) is False
