"""``mycoach.tools.replay_vitals`` (#317) on fabricated history, and that it can't write."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine

from mycoach.models.activity import Activity
from mycoach.models.health import DailyHealthSnapshot
from mycoach.models.life_context import LifeContextEpisode
from mycoach.models.user import User
from mycoach.tools.replay_vitals import History, load_history, make_read_only, report
from tests.conftest import test_session as db_session

FIRST = date(2026, 9, 1)
TODAY = date(2026, 11, 30)
ILL = date(2026, 11, 10)
HARD_NIGHT = date(2026, 10, 20)
OFF = {"resting_hr": 62, "breathing": 17.0}


def _snapshot(day: date, resting_hr: int = 50, breathing: float | None = None) -> Any:
    wobble = 0.2 if day.toordinal() % 2 else -0.2
    payload = {
        "respiration": {
            "avgWakingRespirationValue": 15.0,
            "avgSleepRespirationValue": 14 + wobble if breathing is None else breathing,
        },
        "sleep": {"avgSkinTempDeviationC": wobble, "dailySleepDTO": {"userNote": "private"}},
    }
    return DailyHealthSnapshot(
        user_id=1,
        snapshot_date=day,
        resting_hr=resting_hr,
        hrv_last_night_ms=60,
        hrv_baseline_low_upper=45,
        raw_data=json.dumps(payload),
        data_source="garmin",
    )


async def _seed(off: set[date], *, illness: bool = True) -> None:
    async with db_session() as session:
        session.add(User(id=1, email="athlete@example.com", name="Athlete"))
        await session.flush()
        for i in range((TODAY - FIRST).days + 1):
            day = FIRST + timedelta(days=i)
            session.add(_snapshot(day, **(OFF if day in off else {})))  # type: ignore[arg-type]
        if illness:
            session.add(
                LifeContextEpisode(
                    user_id=1,
                    kind="illness",
                    severity="sick",
                    started_on=ILL,
                    ended_on=ILL + timedelta(days=3),
                    note="secret note",
                )
            )
        session.add(
            Activity(
                user_id=1,
                external_id="ride",
                sport="cardio",
                title="Secret title",
                start_time=datetime.combine(HARD_NIGHT - timedelta(days=1), datetime.min.time())
                + timedelta(hours=18),
                duration_minutes=120,
                data_source="garmin",
            )
        )
        await session.commit()


async def _load(**kwargs: Any) -> History:
    async with db_session() as session:
        return await load_history(session, 1, today=TODAY, **kwargs)


async def test_it_replays_false_alarms_and_illnesses() -> None:
    await _seed({HARD_NIGHT, ILL - timedelta(days=1), ILL, ILL + timedelta(days=1)})

    out = report(await _load())

    first = out.split("== 2.")[1].split("== 3.")[0]
    assert f"{HARD_NIGHT}  ASK" in first
    assert "hard session the day before" in first
    assert f"{ILL - timedelta(days=1)}  ASK" in first  # not yet ill, so it asks
    assert "1 day(s) before an illness" in first
    assert f"{ILL}  quiet" in first  # already logged as ill
    assert "illness day 1" in first
    assert (
        f"{ILL} to {ILL + timedelta(days=3)} (sick): {ILL - timedelta(days=1)} (1 day(s) before)"
        in first
    )
    # The morning before the illness is an early catch, so only the hard session counts.
    assert "(1 in all)" in first


async def test_it_reports_the_keys_it_found() -> None:
    await _seed(set())
    out = report(await _load())
    assert "breathing read from: respiration.avgSleepRespirationValue" in out
    assert "skin temperature read from: sleep.avgSkinTempDeviationC" in out
    assert "respiration.avgWakingRespirationValue" in out
    assert "sleeping breathing rate: 91/91" in out


async def test_a_key_can_be_named() -> None:
    await _seed(set())
    history = await _load(breathing_key="respiration.avgWakingRespirationValue")
    assert {d.night.breathing for d in history.days} == {15.0}


async def test_it_prints_no_titles_notes_or_other_payload_text() -> None:
    await _seed({HARD_NIGHT, ILL})
    out = report(await _load()).lower()
    assert "secret" not in out
    assert "private" not in out


async def test_since_limits_what_is_judged_but_not_the_baselines() -> None:
    await _seed({HARD_NIGHT, ILL})
    out = report(await _load(), since=ILL)
    assert f"{HARD_NIGHT}  " not in out
    assert f"{ILL}  quiet" in out
    assert "21/21 nights had enough to judge" in out


async def test_without_logged_illnesses_it_says_the_catch_rate_is_unknown() -> None:
    await _seed(set(), illness=False)
    assert "how many illnesses it would catch is unknown" in report(await _load())


async def test_days_with_no_payload_are_reported_not_judged() -> None:
    async with db_session() as session:
        for raw in (None, "not json", "[]"):
            day = FIRST + timedelta(days=len(str(raw)))
            session.add(DailyHealthSnapshot(user_id=1, snapshot_date=day, raw_data=raw))
        await session.commit()
    out = report(await _load())
    assert "breathing read from: not found" in out
    assert "0/3 nights had enough to judge" in out
    assert "not enough nights to say" in out


async def test_no_history() -> None:
    assert report(await _load()) == "No Garmin health snapshots found."


async def test_the_database_refuses_a_write(tmp_path: Path) -> None:
    url = f"sqlite+aiosqlite:///{tmp_path}/ro.db"
    writable = create_async_engine(url)
    async with writable.begin() as conn:
        await conn.execute(text("CREATE TABLE t (x INTEGER)"))
    await writable.dispose()

    engine = create_async_engine(url)
    make_read_only(engine)
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM t"))).scalar() == 0
        with pytest.raises(OperationalError, match="readonly"):
            await conn.execute(text("INSERT INTO t VALUES (1)"))
    await engine.dispose()
