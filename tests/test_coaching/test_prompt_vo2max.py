"""The ``vo2max_summary`` variable of the daily briefing prompt (#200).

Code computes the weekly means and the 4-week change; the prompt hands the coach the same
numbers the email shows, and the rules to interpret them.
"""

from datetime import date, timedelta

from mycoach.coaching.prompt_builder import (
    Operation,
    compile_prompt,
    daily_briefing_variables,
)
from mycoach.coaching.vo2max import Vo2maxSummary, summarize_vo2max

YESTERDAY = date(2026, 11, 30)


def _summary(*weekly: float | None) -> Vo2maxSummary:
    values = [v for w in weekly for v in [w] * 7]
    start = YESTERDAY - timedelta(days=len(values) - 1)
    return summarize_vo2max(
        [{"date": str(start + timedelta(days=i)), "vo2_max": v} for i, v in enumerate(values)]
    )


def _variables(vo2max: Vo2maxSummary | None) -> dict[str, str]:
    return dict(
        daily_briefing_variables(
            health_today={}, health_trends=[], recent_activities=[], vo2max=vo2max
        )
    )


def test_without_readings() -> None:
    assert _variables(None)["vo2max_summary"] == "No VO2max readings in the last 8 weeks."
    assert _variables(_summary(*[None] * 8))["vo2max_summary"] == (
        "No VO2max readings in the last 8 weeks."
    )


def test_a_trend_gives_both_averages_the_change_and_the_weeks() -> None:
    text = _variables(_summary(44.0, 45.0, 45.0, 46.0, 46.5, 47.0, None, 47.5))["vo2max_summary"]

    assert text == "\n".join(
        [
            "Latest weekly mean: 47.5 ml/kg/min (last reading Mon 30 Nov)",
            "Last 4 weeks avg: 47.0; previous 4 weeks avg: 45.0",
            "Change: +2.0 (up)",
            "Weekly means, oldest first (week ending): 12 Oct 44.0; 19 Oct 45.0; 26 Oct 45.0;"
            " 2 Nov 46.0; 9 Nov 46.5; 16 Nov 47.0; 23 Nov no data; 30 Nov 47.5",
        ]
    )


def test_a_change_within_one_unit_is_called_noise() -> None:
    text = _variables(_summary(*[45.0] * 4, *[45.6] * 4))["vo2max_summary"]

    assert "Change: +0.6 (steady: within +/-1.0, noise)" in text


def test_without_a_trend_says_it_is_still_building() -> None:
    text = _variables(_summary(None, None, None, None, None, None, 46.0, 47.0))["vo2max_summary"]

    assert "Latest weekly mean: 47.0 ml/kg/min (last reading Mon 30 Nov)" in text
    assert "Trend: still building (needs 2+ weeks with a reading in each 4-week half)" in text
    assert "Change:" not in text


def test_the_compiled_briefing_carries_the_summary_and_the_rules() -> None:
    variables = daily_briefing_variables(
        health_today={},
        health_trends=[],
        recent_activities=[],
        vo2max=_summary(44.0, 45.0, 45.0, 46.0, 46.5, 47.0, 47.0, 47.5),
    )

    user = compile_prompt(Operation.DAILY_BRIEFING, variables).user

    assert "## VO2max (8 weeks ending yesterday)\n" + variables["vo2max_summary"] in user
    assert "VO2max rules" in user
    assert "never a single reading" in user
    assert "population norms" in user
    assert "the steps, Zone 2, body and VO2max blocks" in user
