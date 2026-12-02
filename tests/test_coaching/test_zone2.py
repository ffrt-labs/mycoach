"""Weekly Zone 2 minutes as the briefing shows them: the current Mon-Sun week to date
against the target, last week's total, and the week's intensity mix (#203)."""

import json
from datetime import date
from typing import Any

from mycoach.coaching.zone2 import summarize_zone2

TODAY = date(2026, 12, 3)  # a Thursday; the week started Mon 30 Nov


def _activity(start: str, sport: str = "running", **minutes: float) -> dict[str, Any]:
    """An activity starting at ``start`` with ``z1=..``-style minutes in Garmin's format."""
    zones = [{"zoneNumber": int(z[1:]), "secsInZone": round(m * 60)} for z, m in minutes.items()]
    return {
        "sport": sport,
        "start_time": start,
        "hr_zones": json.dumps(zones) if zones else None,
    }


def test_this_weeks_zone_2_minutes_count_against_the_target() -> None:
    summary = summarize_zone2(
        this_week=[
            _activity("2026-11-30 07:00:00", z1=5, z2=40, z3=3),
            _activity("2026-12-02 18:30:00", z2=55, z4=2, z5=1),
        ],
        last_week=[_activity("2026-11-25 07:00:00", z2=120)],
        today=TODAY,
        target=180,
    )

    assert summary.target == 180
    assert summary.this_week_minutes == 95
    assert summary.last_week_minutes == 120
    assert summary.days_elapsed == 4
    assert summary.fill_pct == 53
    assert summary.bands == {"Z1": 5, "Z2": 95, "Z3": 3, "Z4–5": 3}
    assert summary.without_zone_data == 0
    assert summary.has_data


def test_an_empty_fortnight_has_no_data() -> None:
    summary = summarize_zone2(this_week=[], last_week=[], today=TODAY, target=180)

    assert summary.this_week_minutes == 0
    assert summary.last_week_minutes == 0
    assert summary.bands == {"Z1": 0, "Z2": 0, "Z3": 0, "Z4–5": 0}
    assert summary.fill_pct == 0
    assert not summary.has_data


def test_every_sport_counts() -> None:
    summary = summarize_zone2(
        this_week=[
            _activity("2026-11-30 07:00:00", "running", z2=30),
            _activity("2026-12-01 07:00:00", "cycling", z2=45),
            _activity("2026-12-01 18:00:00", "swimming", z2=20),
            _activity("2026-12-02 12:00:00", "padel", z2=10, z4=15),
        ],
        last_week=[],
        today=TODAY,
        target=180,
    )

    assert summary.this_week_minutes == 105
    assert summary.with_zone_data == 4


def test_activities_without_usable_zone_data_add_nothing_and_are_counted() -> None:
    unparseable = {"sport": "gym", "start_time": "2026-12-01 08:00:00", "hr_zones": "{not json"}
    summary = summarize_zone2(
        this_week=[
            _activity("2026-11-30 07:00:00", z2=40),
            _activity("2026-12-01 18:00:00", "gym"),  # no hr_zones at all
            unparseable,
        ],
        last_week=[],
        today=TODAY,
        target=180,
    )

    assert summary.this_week_minutes == 40
    assert summary.with_zone_data == 1
    assert summary.without_zone_data == 2


def test_only_activities_with_no_zone_data_mean_no_data() -> None:
    summary = summarize_zone2(
        this_week=[_activity("2026-11-30 07:00:00", "gym")],
        last_week=[],
        today=TODAY,
        target=180,
    )

    assert summary.without_zone_data == 1
    assert not summary.has_data


def test_last_weeks_sunday_counts_for_last_week_and_this_mondays_for_this_week() -> None:
    sunday = _activity("2026-11-29 19:00:00", z2=50)
    monday = _activity("2026-11-30 06:00:00", z2=30)
    summary = summarize_zone2(
        # The lists are taken as given: misplaced rows still land in their own week only.
        this_week=[sunday, monday],
        last_week=[sunday, monday, _activity("2026-11-22 10:00:00", z2=99)],
        today=TODAY,
        target=180,
    )

    assert summary.this_week_minutes == 30
    assert summary.last_week_minutes == 50


def test_activities_after_today_do_not_count_toward_this_week() -> None:
    summary = summarize_zone2(
        this_week=[
            _activity("2026-12-02 07:00:00", z2=30),
            _activity("2026-12-04 07:00:00", z2=60),
        ],
        last_week=[],
        today=TODAY,
        target=180,
    )

    assert summary.this_week_minutes == 30


def test_on_a_monday_last_weeks_total_carries_the_block() -> None:
    summary = summarize_zone2(
        this_week=[],
        last_week=[_activity("2026-11-26 07:00:00", z2=160)],
        today=date(2026, 11, 30),
        target=180,
    )

    assert summary.days_elapsed == 1
    assert summary.this_week_minutes == 0
    assert summary.last_week_minutes == 160
    assert summary.has_data


def test_the_bar_fills_to_the_target_and_no_further() -> None:
    summary = summarize_zone2(
        this_week=[_activity("2026-11-30 07:00:00", z2=240)], last_week=[], today=TODAY, target=200
    )

    assert summary.this_week_minutes == 240
    assert summary.fill_pct == 100


def test_minutes_to_go_count_down_to_the_target_and_stop_there() -> None:
    short = summarize_zone2(
        this_week=[_activity("2026-11-30 07:00:00", z2=95)], last_week=[], today=TODAY, target=180
    )
    met = summarize_zone2(
        this_week=[_activity("2026-11-30 07:00:00", z2=95)], last_week=[], today=TODAY, target=0
    )

    assert (short.minutes_to_go, short.target_met) == (85, False)
    assert (met.minutes_to_go, met.target_met, met.fill_pct) == (0, True, 100)
    assert short.other_bands == {"Z1": 0, "Z3": 0, "Z4–5": 0}
