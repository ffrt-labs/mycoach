"""Today's Vitals check (#319): when it asks, what it names, and its prompt flags."""

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from mycoach.coaching.life_context import Episode
from mycoach.coaching.prompt_builder import Operation, compile_prompt, daily_briefing_variables
from mycoach.coaching.vitals import Night
from mycoach.coaching.vitals_check import (
    PossibleCause,
    VitalsCheck,
    check_vitals,
    load_vitals_check,
)
from mycoach.models.activity import Activity
from mycoach.models.health import DailyHealthSnapshot
from mycoach.models.life_context import EpisodeKind, IllnessSeverity, LifeContextEpisode
from mycoach.models.user import User
from tests.conftest import test_session as db_session

TODAY = date(2026, 12, 16)  # a Wednesday
OFF: dict[str, Any] = {"resting_hr": 60, "hrv_ms": 40}


def _nights(*last: dict[str, Any]) -> list[Night]:
    """Six usual weeks ending today, the most recent nights changed by ``last``."""
    nights = [Night(TODAY - timedelta(days=i), 50, 60, 45, 13.0 + i % 2) for i in range(41, -1, -1)]
    for i, changes in enumerate(reversed(last)):
        nights[-1 - i] = replace(nights[-1 - i], **changes)
    return nights


def _check(*last: dict[str, Any], episodes: Sequence[Episode] = (), **kwargs: Any) -> VitalsCheck:
    found = check_vitals(_nights(*last), TODAY, episodes=episodes, **kwargs)
    assert found is not None
    return found


def _illness(start: int, end: int | None) -> Episode:
    """From ``start`` to ``end`` days before today; None while still ill."""
    return Episode(
        1,
        EpisodeKind.ILLNESS,
        TODAY - timedelta(days=start),
        None if end is None else TODAY - timedelta(days=end),
        severity=IllnessSeverity.SICK,
    )


def test_a_usual_night_asks_nothing() -> None:
    assert not _check().asks


def test_one_vital_off_asks_nothing() -> None:
    assert not _check({"breathing": 17}).asks


def test_two_vitals_off_ask() -> None:
    check = _check(OFF)
    assert check.asks
    assert check.causes == ()


def test_it_asks_two_mornings_running_and_no_more() -> None:
    assert _check(OFF, OFF).asks
    assert not _check(OFF, OFF, OFF).asks
    assert _check(OFF, OFF, {}, OFF).asks


def test_an_open_illness_silences_it() -> None:
    check = _check(OFF, episodes=[_illness(1, None)])
    assert (check.asks, check.ill) == (False, True)


def test_a_ramp_back_silences_it() -> None:
    check = _check(OFF, episodes=[_illness(5, 1)])
    assert (check.asks, check.ramping_back) == (False, True)


def test_mornings_silenced_by_an_illness_do_not_use_up_the_limit() -> None:
    # Off for twelve nights: ill for the first, back to full training two days ago.
    check = _check(*[OFF] * 12, episodes=[_illness(12, 5)])
    assert check.ramping_back is True
    later = _check(*[OFF] * 12, episodes=[_illness(12, 9)])
    assert later.asks is False  # it already asked on two mornings after the ramp-back


def test_a_trip_and_a_hard_session_are_named_not_silencing() -> None:
    trip = Episode(2, EpisodeKind.TRAVEL, TODAY - timedelta(days=3), None)
    check = _check(OFF, episodes=[trip], hard_session_yesterday=True)
    assert check.asks
    assert check.causes == (PossibleCause.TRAVEL, PossibleCause.HARD_SESSION)


def test_no_snapshot_for_last_night_is_no_check() -> None:
    assert check_vitals(_nights()[:-1], TODAY) is None
    assert check_vitals([], TODAY) is None


async def _seed(*, hard_on: date | None = None, ill: bool = False) -> None:
    async with db_session() as session:
        session.add(User(id=1, email="a@example.com", name="A"))
        await session.flush()
        for n in _nights(OFF):
            session.add(
                DailyHealthSnapshot(
                    user_id=1,
                    snapshot_date=n.day,
                    resting_hr=n.resting_hr,
                    hrv_last_night_ms=n.hrv_ms,
                    hrv_baseline_low_upper=n.hrv_low_upper,
                    sleep_respiration_avg=n.breathing,
                    raw_data=json.dumps({}),
                    data_source="garmin",
                )
            )
        if hard_on is not None:
            session.add(
                Activity(
                    user_id=1,
                    external_id="long",
                    sport="cardio",
                    title="Ride",
                    start_time=datetime(hard_on.year, hard_on.month, hard_on.day, 17),
                    duration_minutes=120,
                    data_source="garmin",
                )
            )
        if ill:
            session.add(
                LifeContextEpisode(user_id=1, kind="illness", severity="mild", started_on=TODAY)
            )
        await session.commit()


async def _load() -> VitalsCheck:
    async with db_session() as session:
        check = await load_vitals_check(session, 1, TODAY)
    assert check is not None
    return check


async def test_loading_reads_the_stored_nights_and_yesterdays_session() -> None:
    await _seed(hard_on=TODAY - timedelta(days=1))
    check = await _load()
    assert check.asks
    assert check.causes == (PossibleCause.HARD_SESSION,)
    assert check.assessment.breathing_baseline is not None


@pytest.mark.parametrize("days_ago", [0, 2])
async def test_only_yesterdays_session_can_explain_last_night(days_ago: int) -> None:
    await _seed(hard_on=TODAY - timedelta(days=days_ago))
    assert (await _load()).causes == ()


async def test_an_illness_logged_today_stops_the_question() -> None:
    await _seed(ill=True)
    check = await _load()
    assert (check.asks, check.ill) == (False, True)


def _block(check: VitalsCheck | None) -> str:
    return daily_briefing_variables(
        health_today={}, health_trends=[], recent_activities=[], vitals=check
    )["vitals_check"]


def test_the_prompt_gets_flags_and_no_readings() -> None:
    assert _block(_check(OFF | {"breathing": None}, hard_session_yesterday=True)) == (
        "- Resting HR: outside the usual range\n"
        "- HRV last night: outside the usual range\n"
        "- Breathing rate asleep: unknown\n"
        "- email_asks_feeling_ill: yes\n"
        "- Other possible causes: hard session"
    )


def test_an_unread_check_infers_nothing() -> None:
    assert _block(None) == "No Vitals check for last night. Infer nothing from its absence."


def test_the_compiled_briefing_carries_the_block_and_its_rules() -> None:
    variables = daily_briefing_variables(
        health_today={}, health_trends=[], recent_activities=[], vitals=_check(OFF)
    )
    user = compile_prompt(Operation.DAILY_BRIEFING, variables).user
    assert "- email_asks_feeling_ill: yes" in user
    assert "Don't ask again, don't diagnose" in user
