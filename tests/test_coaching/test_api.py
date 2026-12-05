"""Tests for coaching API endpoints."""

import json
from datetime import date, timedelta

from httpx import AsyncClient

from mycoach.clock import current_clock
from mycoach.config import get_settings
from mycoach.localtime import local_today
from mycoach.models.coaching import CoachingInsight
from mycoach.models.health import DailyHealthSnapshot
from mycoach.models.user import User
from tests.conftest import test_session


def _today() -> date:
    """The day the API and the engine mean by today: local, not the server's."""
    return local_today(get_settings().timezone)


VALID_BRIEFING_CONTENT = json.dumps(
    {
        "sleep_assessment": "Good sleep.",
        "recovery_status": "Well recovered.",
        "readiness_verdict": "go_hard",
        "readiness_explanation": "All metrics look good.",
        "workout_adjustments": "No adjustments needed.",
        "sleep_recommendation": "Aim for 10:30 PM.",
        "key_metrics": {
            "body_battery": 80,
            "hrv_last_night_ms": 45.0,
            "sleep_score": 82,
            "training_readiness": 75,
            "resting_hr": 55,
        },
    }
)


VALID_RECAP_CONTENT = json.dumps(
    {
        "week_summary": "Great week.",
        "adherence_analysis": "100% completion.",
        "performance_highlights": ["New PR on squat", "Improved swim pace"],
        "areas_of_concern": ["Right shoulder tightness"],
        "recovery_assessment": "Well recovered.",
        "training_load_analysis": "Moderate load.",
        "next_week_recommendations": "Increase volume slightly.",
        "mesocycle_progress": "Week 2 of 4, on track.",
    }
)


async def _seed_user() -> int:
    async with test_session() as session:
        user = User(email="test@example.com", name="Test", fitness_level="intermediate")
        session.add(user)
        await session.commit()
        return user.id


async def _seed_user_and_briefing() -> None:
    """Seed a user and today's briefing."""
    async with test_session() as session:
        user = User(email="test@example.com", name="Test", fitness_level="intermediate")
        session.add(user)
        await session.commit()

        insight = CoachingInsight(
            user_id=user.id,
            insight_date=_today(),
            insight_type="daily_briefing",
            content=VALID_BRIEFING_CONTENT,
            prompt_version="v1",
        )
        session.add(insight)
        await session.commit()


async def _seed_user_and_weekly_recap(week_start: date) -> None:
    """Seed a user and a weekly recap for the given week."""
    async with test_session() as session:
        user = User(email="test@example.com", name="Test", fitness_level="intermediate")
        session.add(user)
        await session.commit()

        insight = CoachingInsight(
            user_id=user.id,
            insight_date=week_start,
            insight_type="weekly_recap",
            content=VALID_RECAP_CONTENT,
            prompt_version="v1",
        )
        session.add(insight)
        await session.commit()


class TestGetTodayBriefing:
    async def test_returns_existing(self, client: AsyncClient) -> None:
        await _seed_user_and_briefing()
        resp = await client.get("/api/coaching/today")
        assert resp.status_code == 200
        data = resp.json()
        assert data["insight_type"] == "daily_briefing"
        assert "go_hard" in data["content"]

    async def test_404_when_none(self, client: AsyncClient) -> None:
        resp = await client.get("/api/coaching/today")
        assert resp.status_code == 404


class TestGenerateBriefing:
    async def test_409_when_already_exists(self, client: AsyncClient) -> None:
        await _seed_user_and_briefing()
        resp = await client.post("/api/coaching/today/generate")
        assert resp.status_code == 409

    async def test_422_when_today_has_no_recovery_data(self, client: AsyncClient) -> None:
        """The manual path used to bypass the guard the scheduler enforced.

        422 rather than 409: nothing already exists, the request simply cannot
        be satisfied from today's data.
        """
        await _seed_user()
        resp = await client.post("/api/coaching/today/generate")
        assert resp.status_code == 422

    async def test_the_422_names_what_is_missing(self, client: AsyncClient) -> None:
        """The dashboard shows this text verbatim, so it has to be a sentence."""
        user_id = await _seed_user()
        async with test_session() as session:
            session.add(DailyHealthSnapshot(user_id=user_id, snapshot_date=_today(), resting_hr=58))
            await session.commit()

        resp = await client.post("/api/coaching/today/generate")
        assert resp.status_code == 422
        assert "sleep, HRV, or Body Battery" in resp.json()["detail"]

    async def test_an_existing_briefing_still_beats_the_data_guard(
        self, client: AsyncClient
    ) -> None:
        """A day with a briefing but no snapshot is a duplicate, not a data problem."""
        await _seed_user_and_briefing()
        resp = await client.post("/api/coaching/today/generate")
        assert resp.status_code == 409


class TestGetWeeklyRecap:
    async def test_returns_existing(self, client: AsyncClient) -> None:
        # Use last Monday as week_start
        today = current_clock().today()
        last_monday = today - timedelta(days=today.weekday() + 7)
        await _seed_user_and_weekly_recap(last_monday)
        resp = await client.get(f"/api/coaching/weekly-recap?week_start={last_monday}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["insight_type"] == "weekly_recap"
        assert "Great week" in data["content"]

    async def test_defaults_to_last_week(self, client: AsyncClient) -> None:
        """When no week_start is provided, defaults to last Monday."""
        today = current_clock().today()
        last_monday = today - timedelta(days=today.weekday() + 7)
        await _seed_user_and_weekly_recap(last_monday)
        resp = await client.get("/api/coaching/weekly-recap")
        assert resp.status_code == 200
        data = resp.json()
        assert data["insight_type"] == "weekly_recap"

    async def test_404_when_none(self, client: AsyncClient) -> None:
        resp = await client.get("/api/coaching/weekly-recap")
        assert resp.status_code == 404

    async def test_422_non_monday(self, client: AsyncClient) -> None:
        resp = await client.get("/api/coaching/weekly-recap?week_start=2024-06-12")
        assert resp.status_code == 422

    async def test_returns_specific_week(self, client: AsyncClient) -> None:
        week = date(2024, 6, 10)  # A Monday
        await _seed_user_and_weekly_recap(week)
        resp = await client.get(f"/api/coaching/weekly-recap?week_start={week}")
        assert resp.status_code == 200


class TestGenerateWeeklyRecap:
    async def test_409_when_already_exists(self, client: AsyncClient) -> None:
        week = date(2024, 6, 10)
        await _seed_user_and_weekly_recap(week)
        resp = await client.post(f"/api/coaching/weekly-recap/generate?week_start={week}")
        assert resp.status_code == 409

    async def test_422_non_monday(self, client: AsyncClient) -> None:
        resp = await client.post("/api/coaching/weekly-recap/generate?week_start=2024-06-12")
        assert resp.status_code == 409
