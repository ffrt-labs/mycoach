"""Weekly strength minutes (#320): what counts, the average, and the coach's flag."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest

from mycoach.coaching.life_context import Episode
from mycoach.coaching.prompt_builder import Operation, compile_prompt, weekly_recap_variables
from mycoach.coaching.strength_minutes import (
    StrengthMinutesSummary,
    load_strength_minutes,
    summarize_strength_minutes,
)
from mycoach.email.recap_views import strength_minutes_line
from mycoach.models.activity import Activity
from mycoach.models.life_context import EpisodeKind, LifeContextEpisode
from mycoach.models.user import User
from tests.conftest import test_session as db_session

WEEK = date(2026, 12, 7)  # a Monday


def _gym(minutes: int | None) -> dict[str, Any]:
    return {"sport": "gym", "duration_minutes": minutes}


def _summary(*weeks: list[dict[str, Any]], ill: bool = False) -> StrengthMinutesSummary:
    padded = [[]] * (4 - len(weeks)) + list(weeks)
    starts = [WEEK - timedelta(days=7 * i) for i in (3, 2, 1, 0)]
    episode = Episode(1, EpisodeKind.ILLNESS, WEEK, WEEK)
    return summarize_strength_minutes(
        list(zip(starts, padded, strict=True)), [episode] if ill else []
    )


def test_only_gym_activities_count_at_their_full_time() -> None:
    summary = _summary([_gym(40), _gym(34), {"sport": "running", "duration_minutes": 60}])
    assert (summary.week.minutes, summary.week.sessions) == (74, 2)


def test_a_week_without_strength_pulls_the_average_down() -> None:
    assert _summary([_gym(60)], [_gym(60)], [], [_gym(70)]).average == 48  # 47.5, halves up


@pytest.mark.parametrize(
    ("before", "this_week", "below"),
    [
        ([_gym(29)], [_gym(29)], True),
        ([], [], True),
        ([_gym(30)], [], False),
        ([], [_gym(15), _gym(15)], False),
        ([], [_gym(None)], None),  # it could have reached the floor
        ([], [_gym(None), _gym(30)], False),
    ],
)
def test_the_flag_needs_two_weeks_under_the_floor(
    before: list[dict[str, Any]], this_week: list[dict[str, Any]], below: bool | None
) -> None:
    assert _summary(before, this_week).below_floor is below


def test_an_illness_or_a_trip_excuses_the_weeks() -> None:
    assert _summary([], [], ill=True).below_floor is False


async def test_loading_counts_watch_only_sessions_and_reads_both_weeks_episodes() -> None:
    async with db_session() as session:
        session.add(User(id=1, email="a@example.com", name="A"))
        await session.flush()
        for i, (day, sport) in enumerate(
            [(WEEK, "gym"), (WEEK + timedelta(days=6), "gym"), (WEEK + timedelta(days=7), "gym")]
        ):
            session.add(
                Activity(
                    user_id=1,
                    external_id=f"watch-{i}",
                    sport=sport,
                    title="Strength",
                    start_time=datetime(day.year, day.month, day.day, 18),
                    duration_minutes=20,
                    data_source="garmin",
                )
            )
        session.add(
            LifeContextEpisode(
                user_id=1,
                kind="travel",
                started_on=WEEK - timedelta(days=20),
                ended_on=WEEK - timedelta(days=7),  # the Monday of the week before
            )
        )
        await session.commit()
        summary = await load_strength_minutes(session, 1, WEEK)
        later = await load_strength_minutes(session, 1, WEEK + timedelta(days=7))

    assert (summary.week.minutes, summary.week.sessions) == (40, 2)
    assert summary.excused
    assert not later.excused


@pytest.mark.parametrize(
    ("summary", "value", "sub"),
    [
        (
            _summary([_gym(60)], [_gym(72)], [_gym(66)], [_gym(40), _gym(34)]),
            "74 min over 2 sessions",
            "4-week average 68 min · floor 30 min a week",
        ),
        (_summary([_gym(40)]), "40 min over 1 session", "4-week average 10 min"),
        (_summary([_gym(40)], []), "No strength sessions", "4-week average 10 min"),
        (_summary([_gym(None)]), "0 min over 1 session", "1 without a recorded time"),
    ],
)
def test_the_email_line(summary: StrengthMinutesSummary, value: str, sub: str) -> None:
    line = strength_minutes_line(summary)
    assert line is not None
    assert line.value == value
    assert sub in line.sub


def test_no_strength_in_four_weeks_shows_no_line() -> None:
    assert strength_minutes_line(_summary()) is None
    assert strength_minutes_line(None) is None


@pytest.mark.parametrize(
    ("summary", "flag"),
    [
        (_summary([], []), "running: yes"),
        (_summary([_gym(45)]), "running: no"),
        (_summary([], [], ill=True), "running: no (an illness or a trip touched these weeks)"),
        (_summary([], [_gym(None)]), "running: unknown"),
        (None, "running: unknown"),
    ],
)
def test_the_prompt_carries_the_flag(summary: StrengthMinutesSummary | None, flag: str) -> None:
    variables = weekly_recap_variables(
        week_start=WEEK,
        plan_adherence=None,
        weekly_activities=[],
        health_trends=[],
        strength_minutes=summary,
    )
    assert variables["strength_minutes"].endswith(flag)
    user = compile_prompt(Operation.WEEKLY_RECAP, variables).user
    assert variables["strength_minutes"] in user
    assert "never restate or recompute them" in user
