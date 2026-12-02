"""The resting HR line in the daily briefing's ``health_data`` (#201).

Code computes the 7-day avg, the trend and "elevated"; the coach gets the same numbers
the email shows, inside the existing ``health_data`` variable: no new prompt variable.
"""

from mycoach.coaching.prompt_builder import (
    Operation,
    compile_prompt,
    daily_briefing_variables,
)
from mycoach.coaching.resting_hr import RestingHrSummary

TODAY = {"resting_hr": 58, "sleep_score": 80}


def _summary(**overrides: object) -> RestingHrSummary:
    fields: dict[str, object] = dict(
        avg_7d=54, prev_avg_7d=52, change=2, trend="up", today=58, elevated=False
    )
    fields.update(overrides)
    return RestingHrSummary(**fields)  # type: ignore[arg-type]


def _health_data(resting_hr: RestingHrSummary | None, health_today: dict | None = None) -> str:
    variables = daily_briefing_variables(
        health_today=TODAY if health_today is None else health_today,
        health_trends=[],
        recent_activities=[],
        resting_hr=resting_hr,
    )
    return variables["health_data"]


def test_health_data_gains_one_line_with_the_summary() -> None:
    lines = _health_data(_summary()).splitlines()

    assert lines[-1] == (
        "- Resting HR 7-day avg (ending yesterday): 54 bpm; previous 7 days: 52 bpm;"
        " change +2 bpm (up); today 58 bpm, not elevated"
        " (elevated = today at least 5 bpm above the 7-day avg)"
    )
    assert lines[:-1] == _health_data(None).splitlines()


def test_elevated_and_neutral_wording() -> None:
    line = _health_data(_summary(change=-1, trend="neutral", today=60, elevated=True))

    assert "change -1 bpm (neutral: within +/-1 bpm, noise); today 60 bpm, elevated" in line


def test_missing_numbers_are_said_not_zeroed() -> None:
    line = _health_data(
        _summary(avg_7d=None, prev_avg_7d=52, change=None, trend=None, today=None)
    ).splitlines()[-1]

    assert line == (
        "- Resting HR 7-day avg (ending yesterday): not enough readings (needs 4+ days);"
        " previous 7 days: 52 bpm; no trend; today no reading, not elevated"
        " (elevated = today at least 5 bpm above the 7-day avg)"
    )


def test_a_day_without_a_snapshot_still_carries_the_line() -> None:
    text = _health_data(_summary(), health_today={})

    assert text.splitlines()[0] == "No health data available for today."
    assert text.splitlines()[-1].startswith("- Resting HR 7-day avg (ending yesterday): 54 bpm")


def test_the_compiled_briefing_carries_the_line_without_a_new_variable() -> None:
    with_rhr = daily_briefing_variables(
        health_today=TODAY, health_trends=[], recent_activities=[], resting_hr=_summary()
    )
    without = daily_briefing_variables(health_today=TODAY, health_trends=[], recent_activities=[])

    user = compile_prompt(Operation.DAILY_BRIEFING, with_rhr).user

    assert "- Resting HR 7-day avg (ending yesterday): 54 bpm" in user
    assert set(with_rhr) == set(without)
