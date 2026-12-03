"""The week strip view (#276): a "PADEL" or "CARDIO" label is too wide for a 7-column
strip at phone width, so phones list the days, one line each."""

from mycoach.email.plan_views import week_strip
from mycoach.email.tones import TRAVEL_CHIP


def test_each_day_has_a_phone_line_with_its_sessions_sport_minutes_and_intent() -> None:
    days = week_strip(
        [
            {"day_name": "Monday", "sport": "gym", "duration_minutes": 50, "intent": "strength"},
            {"day_of_week": 2, "sport": "swimming", "duration_minutes": 45, "intent": None},
            {"day_of_week": 2, "sport": "padel", "duration_minutes": None, "intent": "skill"},
            {
                "day_of_week": 4,
                "sport": "running",
                "duration_minutes": 40,
                "intent": "aerobic_base",
            },
        ],
        travel_days={4},
    )

    assert [d["line"] for d in days] == [
        "GYM 50′ · strength",
        "Rest",
        "SWIM 45′ + PADEL · skill",
        "Rest",
        "RUN 40′ · aerobic base",
        "Rest",
        "Rest",
    ]
    assert [d["travel"] for d in days] == [None] * 4 + [TRAVEL_CHIP, None, None]
