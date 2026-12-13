"""The recovery flags code computes for Coaching principles v2 (#296).

``poor_night`` (6 h or less of Garmin sleep, Craven 2022) and ``low_hrv_streak``
(HRV below Garmin's Low threshold for 3 nights running). Missing data never sets a
flag: the coach is told it can't tell, and infers nothing.
"""

from datetime import date, timedelta

from mycoach.coaching.hrv import LOW_HRV_STREAK_DAYS, low_hrv_streak
from mycoach.coaching.prompt_builder import (
    PROMPT_VARIABLES,
    Operation,
    compile_prompt,
    daily_briefing_variables,
    post_workout_variables,
)
from mycoach.coaching.recovery_data import (
    POOR_NIGHT_MAX_SLEEP_H,
    RecoveryFlags,
    poor_night,
    recovery_flags,
)
from tests.test_coaching.prompt_cases import CASES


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


# --- The flags together, as the prompts get them --------------------------------------


def test_recovery_flags_read_the_day_and_the_nights_before_it() -> None:
    """The day's snapshot (``get_today_health``) need not carry its own date."""
    today = {
        "sleep_duration_minutes": 310,
        "hrv_last_night_ms": 36.0,
        "hrv_7day_avg": 44.0,
        "hrv_baseline_low": 47.0,
        "hrv_baseline_low_upper": 40.0,
    }
    flags = recovery_flags(today, [_night(1, 38), _night(2, 39)], TODAY)

    assert flags == RecoveryFlags(poor_night=True, low_hrv_streak=True, hrv_below_band=True)


def test_hrv_below_the_band_is_the_7_day_avg_under_the_band() -> None:
    def below(snapshot: dict) -> bool | None:
        return recovery_flags(snapshot, [], TODAY).hrv_below_band

    assert below({"hrv_7day_avg": 47.0, "hrv_baseline_low": 47.0}) is False
    assert below({"hrv_7day_avg": 46.5, "hrv_baseline_low": 47.0}) is True
    assert below({"hrv_7day_avg": 46.5}) is None
    assert below({"hrv_baseline_low": 47.0}) is None


def test_no_health_data_is_no_flag_at_all() -> None:
    assert recovery_flags({}, [], TODAY) == RecoveryFlags()


def _briefing(flags: RecoveryFlags | None, sleep_minutes: int | None = None) -> str:
    """The briefing's flags, the day's snapshot carrying ``sleep_minutes`` of sleep."""
    today = {} if sleep_minutes is None else {"sleep_duration_minutes": sleep_minutes}
    return daily_briefing_variables(
        health_today=today, health_trends=[], recent_activities=[], recovery_flags=flags
    )["recovery_flags"]


def test_the_briefing_states_each_flag_with_its_rule() -> None:
    flags = RecoveryFlags(poor_night=True, low_hrv_streak=True, hrv_below_band=False)

    assert _briefing(flags, sleep_minutes=310) == (
        "- poor_night: yes (last night's sleep 5 h 10 min; set at 6 h or less)\n"
        "- low_hrv_streak: yes (HRV below Garmin's Low threshold on each of the last 3 nights)\n"
        "- HRV 7-day avg below the baseline band: no"
    )


def test_a_flag_that_is_not_set_says_no() -> None:
    flags = RecoveryFlags(poor_night=False, low_hrv_streak=False, hrv_below_band=True)

    assert _briefing(flags, sleep_minutes=445) == (
        "- poor_night: no (last night's sleep 7 h 25 min; set at 6 h or less)\n"
        "- low_hrv_streak: no (HRV below Garmin's Low threshold on each of the last 3 nights)\n"
        "- HRV 7-day avg below the baseline band: yes"
    )


def test_missing_data_is_unknown_and_not_flagged() -> None:
    expected = (
        "- poor_night: unknown (no sleep duration for last night); not flagged\n"
        "- low_hrv_streak: unknown (a night's HRV or Low threshold is missing in the last 3);"
        " not flagged\n"
        "- HRV 7-day avg below the baseline band: unknown (no band or no 7-day avg); not flagged"
    )

    assert _briefing(RecoveryFlags()) == expected
    assert _briefing(None) == expected


def test_the_post_workout_prompt_gets_the_same_flags() -> None:
    flags = RecoveryFlags(poor_night=True)

    variables = post_workout_variables(
        activity={"title": "Run", "sport": "running"},
        gym_details=[],
        planned_session=None,
        similar_activities=[],
        health_context={"sleep_duration_minutes": 330},
        recovery_flags=flags,
    )

    assert variables["recovery_flags"] == _briefing(flags, sleep_minutes=330)


def test_a_poor_night_reaches_the_briefing_with_the_principles_it_triggers() -> None:
    """The evals case: the model sees the flags code set and the v2 principles."""
    operation, inputs = CASES["daily_briefing_poor_night"]
    op = Operation(operation)
    prompt = compile_prompt(op, PROMPT_VARIABLES[op](**inputs))

    assert "- poor_night: yes (last night's sleep 5 h 20 min; set at 6 h or less)" in prompt.user
    assert "- low_hrv_streak: yes" in prompt.user
    assert "- HRV 7-day avg below the baseline band: no" in prompt.user
    assert "Below target: yes" in prompt.user
    assert "When: poor_night." in prompt.system
    assert "When: low_hrv_streak." in prompt.system


def test_the_post_workout_case_carries_the_workout_days_flags() -> None:
    operation, inputs = CASES["post_workout_after_poor_night"]
    op = Operation(operation)
    user = compile_prompt(op, PROMPT_VARIABLES[op](**inputs)).user

    assert "## Recovery flags (computed by code for the workout day)" in user
    assert "- poor_night: yes" in user
