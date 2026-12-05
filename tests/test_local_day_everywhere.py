"""Every "today" is the athlete's day, never the server's date (#227, merged into #288).

Pinned at 23:30 on Sunday 6 Dec 2026 in São Paulo (UTC-3), which is 02:30 on Monday
7 Dec in UTC: the server's date is a day, and a week, ahead of the athlete's. Each test
would read Monday's day or week if it still used the server date.
"""

from collections.abc import Generator
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient

from mycoach.clock import Clock, set_clock
from mycoach.coaching.engine import CoachingEngine
from mycoach.models.activity import Activity
from mycoach.models.availability import WeeklyAvailability
from mycoach.models.coaching import CoachingInsight
from mycoach.models.health import DailyHealthSnapshot
from mycoach.models.plan import WeeklyPlan
from mycoach.models.user import User
from mycoach.scheduler.jobs import _weekly_plan
from tests.conftest import test_session
from tests.test_post_workout.test_engine import _mock_llm_client

HOME = "America/Sao_Paulo"
NOW = datetime(2026, 12, 7, 2, 30, tzinfo=UTC)
SUNDAY = date(2026, 12, 6)  # the athlete's today
THIS_MONDAY = date(2026, 11, 30)  # the athlete's week
NEXT_MONDAY = date(2026, 12, 7)
LAST_MONDAY = date(2026, 11, 23)


@pytest.fixture(autouse=True)
def _pinned(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    monkeypatch.setenv("MYCOACH_TIMEZONE", HOME)
    set_clock(Clock(HOME, now=lambda: NOW))
    yield
    set_clock(None)


async def _seed(*rows: object) -> None:
    async with test_session() as session:
        session.add(User(id=1, email="a@example.com", name="A", fitness_level="intermediate"))
        await session.commit()
        session.add_all(list(rows))
        await session.commit()


def _snapshot(day: date) -> DailyHealthSnapshot:
    return DailyHealthSnapshot(user_id=1, snapshot_date=day, resting_hr=50, data_source="garmin")


def test_the_pinned_instant_is_a_day_apart() -> None:
    assert NOW.date() == NEXT_MONDAY
    from mycoach.clock import current_clock

    assert current_clock().today() == SUNDAY


async def test_plans_current_week_is_the_athletes(client: AsyncClient) -> None:
    await _seed(WeeklyPlan(user_id=1, week_start=THIS_MONDAY, prompt_version="v1", status="active"))

    resp = await client.get("/api/plans/current")

    assert resp.status_code == 200
    assert resp.json()["week_start"] == THIS_MONDAY.isoformat()


async def test_plans_generate_defaults_to_the_athletes_next_monday(client: AsyncClient) -> None:
    engine = MagicMock()
    engine.generate_weekly_plan = AsyncMock(side_effect=ValueError("stop here"))
    with patch("mycoach.api.routes.plans.CoachingEngine", return_value=engine):
        await client.post("/api/plans/generate")

    assert engine.generate_weekly_plan.await_args.args[2] == NEXT_MONDAY


async def test_health_today_and_trends_read_the_athletes_day(client: AsyncClient) -> None:
    await _seed(_snapshot(SUNDAY), _snapshot(date(2026, 12, 5)))

    today = await client.get("/api/health/today")
    trends = await client.get("/api/health/trends?days=1")

    assert today.status_code == 200
    assert today.json()["snapshot_date"] == SUNDAY.isoformat()
    assert {s["snapshot_date"] for s in trends.json()} == {"2026-12-05", "2026-12-06"}


async def test_availability_route_and_page_use_the_athletes_weeks(client: AsyncClient) -> None:
    await _seed(WeeklyAvailability(user_id=1, week_start=NEXT_MONDAY, day_of_week=2, sport="gym"))

    this_week = await client.get("/availability?week=current")
    next_week = await client.get("/availability?week=next")
    route = await client.get("/api/availability/next-week")

    assert "Nov 30 — Dec 06, 2026" in this_week.text
    assert "Dec 07 — Dec 13, 2026" in next_week.text
    assert [s["week_start"] for s in route.json()] == [NEXT_MONDAY.isoformat()]


async def test_history_page_defaults_to_the_athletes_last_week(client: AsyncClient) -> None:
    await _seed()

    resp = await client.get("/history")

    assert '<option value="2026-11-23" selected>' in resp.text


async def test_weekly_recap_api_defaults_to_the_athletes_last_week(client: AsyncClient) -> None:
    await _seed(
        CoachingInsight(
            user_id=1,
            insight_date=LAST_MONDAY,
            insight_type="weekly_recap",
            content="{}",
            prompt_version="v1",
        )
    )

    resp = await client.get("/api/coaching/weekly-recap")

    assert resp.status_code == 200
    assert resp.json()["insight_date"] == LAST_MONDAY.isoformat()


async def test_the_weekly_plan_job_targets_the_athletes_next_week() -> None:
    engine = MagicMock()
    engine.generate_weekly_plan = AsyncMock(side_effect=RuntimeError("stop here"))
    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    with (
        patch("mycoach.scheduler.jobs.CoachingEngine", return_value=engine),
        patch("mycoach.scheduler.jobs.async_session", return_value=session),
        pytest.raises(RuntimeError),
    ):
        await _weekly_plan()

    assert engine.generate_weekly_plan.await_args.args[2] == NEXT_MONDAY


async def test_a_late_workout_reads_its_local_days_health() -> None:
    """23:30 local on Sunday is stored as 02:30 UTC Monday; Sunday's snapshot applies."""
    async with test_session() as session:
        session.add(User(id=1, email="a@example.com", name="A", fitness_level="intermediate"))
        await session.commit()
        activity = Activity(
            user_id=1,
            sport="running",
            title="Late run",
            start_time=datetime(2026, 12, 7, 2, 30),
            duration_minutes=30,
            data_source="garmin",
        )
        session.add(activity)
        await session.commit()
        health_today = AsyncMock(return_value={})
        with patch("mycoach.coaching.engine.get_today_health", health_today):
            engine = CoachingEngine(llm_client=_mock_llm_client())
            await engine.generate_post_workout_analysis(session, 1, activity.external_id)

    assert health_today.await_args.args[2] == SUNDAY
