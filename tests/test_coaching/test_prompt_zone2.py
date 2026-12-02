"""The ``zone2_summary`` variable of the daily briefing prompt (#203).

Code sums the week's Zone 2 minutes; the prompt hands the coach the same figures the
email shows, and when to apply the Zone 2 principle.
"""

import json
from datetime import date
from typing import Any

from mycoach.coaching.prompt_builder import (
    Operation,
    compile_prompt,
    daily_briefing_variables,
)
from mycoach.coaching.zone2 import Zone2Summary, summarize_zone2

TODAY = date(2026, 12, 3)  # a Thursday: the week runs Mon 30 Nov to Sun 6 Dec


def _activity(start: str, **minutes: float) -> dict[str, Any]:
    zones = [{"zoneNumber": int(z[1:]), "secsInZone": round(m * 60)} for z, m in minutes.items()]
    return {"start_time": start, "hr_zones": json.dumps(zones) if zones else None}


def _block(summary: Zone2Summary | None) -> str:
    return dict(
        daily_briefing_variables(
            health_today={}, health_trends=[], recent_activities=[], zone2=summary
        )
    )["zone2_summary"]


def test_the_block_carries_the_codes_numbers() -> None:
    summary = summarize_zone2(
        this_week=[
            _activity("2026-11-30 07:00:00", z1=5, z2=40, z3=3),
            _activity("2026-12-02 18:30:00", z2=55, z4=2, z5=1),
            _activity("2026-12-02 08:00:00"),
        ],
        last_week=[_activity("2026-11-25 07:00:00", z2=120)],
        today=TODAY,
        target=180,
    )

    assert _block(summary) == (
        "Weekly Zone 2 target: 180 min (Garmin's HR zones, all sports)\n"
        "This week so far (Mon 30 Nov to today, day 4 of 7): 95 min in Zone 2,"
        " 53% of target, 85 min to go\n"
        "Other bands this week: Z1 5 min, Z3 3 min, Z4–5 3 min\n"
        "Last week (Mon 23 Nov to Sun 29 Nov): 120 min in Zone 2\n"
        "Activities this week without HR zone data: 1 (they add nothing)"
    )


def test_a_met_target_says_so_and_no_missing_data_line() -> None:
    summary = summarize_zone2(
        this_week=[_activity("2026-11-30 07:00:00", z2=200)],
        last_week=[],
        today=TODAY,
        target=180,
    )

    block = _block(summary)
    assert "200 min in Zone 2, target met" in block
    assert "Last week (Mon 23 Nov to Sun 29 Nov): 0 min in Zone 2" in block
    assert "without HR zone data" not in block


def test_no_zone_data_in_either_week_is_one_explicit_line() -> None:
    summary = summarize_zone2(this_week=[], last_week=[], today=TODAY, target=180)

    assert _block(summary) == (
        "No HR zone data from any activity this week or last week."
        " Infer nothing about Zone 2 volume."
    )


def test_an_unreadable_summary_reads_as_no_data() -> None:
    assert "Infer nothing about Zone 2 volume." in _block(None)


def test_the_compiled_briefing_carries_the_block_and_its_rules() -> None:
    summary = summarize_zone2(
        this_week=[_activity("2026-11-30 07:00:00", z2=40)],
        last_week=[],
        today=TODAY,
        target=180,
    )
    variables = daily_briefing_variables(
        health_today={}, health_trends=[], recent_activities=[], zone2=summary
    )

    user = compile_prompt(Operation.DAILY_BRIEFING, variables).user

    assert "## Zone 2 this week (Mon-Sun)\nWeekly Zone 2 target: 180 min" in user
    assert "never restate or recompute them" in user


def test_the_email_is_said_to_show_the_zone2_block() -> None:
    variables = daily_briefing_variables(health_today={}, health_trends=[], recent_activities=[])

    user = compile_prompt(Operation.DAILY_BRIEFING, variables).user

    assert "the steps, Zone 2, body and VO2max blocks" in user
