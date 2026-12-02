"""The ``sleep_regularity_summary`` variable of the daily briefing prompt (#202).

Code computes the wake and bedtime spread over the 7 nights ending last night; the prompt
hands the coach the same numbers and status the email shows, and when to act on them.
"""

from datetime import date, timedelta

from mycoach.coaching.prompt_builder import (
    Operation,
    compile_prompt,
    daily_briefing_variables,
)
from mycoach.coaching.sleep_regularity import (
    SleepRegularitySummary,
    summarize_sleep_regularity,
)

TODAY = date(2026, 12, 1)  # a Tuesday: the nights run Wed 25 Nov to Tue 1 Dec


def _summary(wakes: list[str | None], beds: list[str | None]) -> SleepRegularitySummary:
    start = TODAY - timedelta(days=6)
    return summarize_sleep_regularity(
        [
            {"date": str(start + timedelta(days=i)), "bed_time": b, "wake_time": w}
            for i, (b, w) in enumerate(zip(beds, wakes, strict=True))
        ]
    )


def _block(summary: SleepRegularitySummary | None) -> str:
    return dict(
        daily_briefing_variables(
            health_today={}, health_trends=[], recent_activities=[], sleep_regularity=summary
        )
    )["sleep_regularity_summary"]


def test_the_block_carries_the_codes_numbers_and_every_night() -> None:
    summary = _summary(
        ["06:15", "07:45", "06:15", None, "07:45", "06:15", "07:45"],
        ["23:30", "00:30", "23:45", "00:15", "23:30", None, "23:30"],
    )

    assert _block(summary) == (
        "Status: variable (wake-time SD: regular up to 30 min, variable up to 60 min,"
        " irregular over 60 min)\n"
        "Wake time SD: 45 min over 6 of 7 nights; mean wake time 07:00\n"
        "Bedtime SD: 24 min\n"
        "Nights, oldest first (bed to wake): Wed 23:30-06:15; Thu 00:30-07:45;"
        " Fri 23:45-06:15; Sat 00:15-no wake time; Sun 23:30-07:45;"
        " Mon no bedtime-06:15; Tue 23:30-07:45"
    )


def test_too_few_bedtimes_say_so_on_the_bedtime_line() -> None:
    summary = _summary(["06:30"] * 7, ["23:00", None, None, None, None, None, "23:10"])

    assert "Bedtime SD: not enough bedtimes (needs 5 of 7 nights)" in _block(summary)
    assert _block(summary).startswith("Status: regular")


def test_with_four_nights_of_wake_data_the_block_is_one_cant_judge_line() -> None:
    summary = _summary(["06:00", None, "09:00", None, "06:30", None, "10:00"], ["23:00"] * 7)

    assert _block(summary) == (
        "Not enough data to judge sleep regularity yet: 4 of 7 nights have a wake time"
        " (needs 5). Infer nothing about sleep timing."
    )


def test_without_a_summary_the_block_says_regularity_cant_be_judged() -> None:
    assert _block(None).startswith("Not enough data to judge sleep regularity yet")


def test_the_briefing_prompt_carries_the_block_and_its_rules() -> None:
    summary = _summary(["05:30", "08:30"] * 3 + [None], ["23:00"] * 7)
    variables = daily_briefing_variables(
        health_today={}, health_trends=[], recent_activities=[], sleep_regularity=summary
    )

    user = compile_prompt(Operation.DAILY_BRIEFING, variables).user

    assert "## Sleep regularity (7 nights ending last night)\nStatus: irregular" in user
    assert "Sleep regularity rules" in user
    assert "When the status is irregular, apply the wake-time principle" in user
    assert "never restate" in user
