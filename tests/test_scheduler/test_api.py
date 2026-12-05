"""Tests for scheduler API endpoints."""

from datetime import datetime
from typing import Any

import pytest
from httpx import AsyncClient

from mycoach.clock import current_clock
from mycoach.main import app
from mycoach.scheduler.scheduler import _running


class _FakeScheduler:
    """Records the one-off jobs the trigger endpoint starts."""

    def __init__(self) -> None:
        self.running = True
        self.added: list[dict[str, Any]] = []

    def add_job(self, func: Any, **kwargs: Any) -> None:
        self.added.append({"func": func, **kwargs})


@pytest.fixture
def fake_scheduler():  # type: ignore[no-untyped-def]
    """Attach a fake scheduler to app.state, and detach it afterward.

    ``app`` is one module-level instance shared across the whole test suite
    (see tests/conftest.py), so a leaked ``app.state.scheduler`` would break
    other scheduler tests depending on run order.
    """
    scheduler = _FakeScheduler()
    app.state.scheduler = scheduler
    yield scheduler
    del app.state.scheduler
    _running.clear()


async def test_scheduler_status_no_scheduler(client: AsyncClient) -> None:
    """When scheduler is not running (test mode), should return empty state."""
    resp = await client.get("/api/system/scheduler")
    assert resp.status_code == 200
    data = resp.json()
    assert data["running"] is False
    assert data["jobs"] == []


class TestTriggerSchedulerJob:
    async def test_503_when_scheduler_not_running(self, client: AsyncClient) -> None:
        # No fake_scheduler fixture here — app.state.scheduler is unset, as in test mode.
        resp = await client.post(
            "/api/system/scheduler/trigger/daily_briefing",
        )
        assert resp.status_code == 503

    async def test_404_for_unknown_job(
        self, client: AsyncClient, fake_scheduler: _FakeScheduler
    ) -> None:
        resp = await client.post(
            "/api/system/scheduler/trigger/nonsense",
        )
        assert resp.status_code == 404
        assert "daily_briefing" in resp.json()["detail"]

    async def test_202_starts_the_job_now_for_today(
        self, client: AsyncClient, fake_scheduler: _FakeScheduler
    ) -> None:
        resp = await client.post(
            "/api/system/scheduler/trigger/daily_briefing",
        )
        assert resp.status_code == 202
        body = resp.json()
        assert body["job_id"] == "daily_briefing"
        assert datetime.fromisoformat(body["scheduled_for"]).tzinfo is not None

        assert len(fake_scheduler.added) == 1
        job, day = fake_scheduler.added[0]["args"]
        assert job == "daily_briefing"
        assert day == current_clock().today()

    async def test_409_while_the_job_is_still_running(
        self, client: AsyncClient, fake_scheduler: _FakeScheduler
    ) -> None:
        await client.post("/api/system/scheduler/trigger/weekly_recap")
        resp = await client.post("/api/system/scheduler/trigger/weekly_recap")

        assert resp.status_code == 409
        assert len(fake_scheduler.added) == 1


async def test_status_lists_every_job_on_the_athletes_clock(
    client: AsyncClient, fake_scheduler: _FakeScheduler
) -> None:
    resp = await client.get("/api/system/scheduler")

    data = resp.json()
    assert data["timezone"] == current_clock().zone_at().key
    assert {j["id"] for j in data["jobs"]} == {
        "garmin_sync",
        "daily_briefing",
        "post_workout_analysis",
        "weekly_plan",
        "weekly_recap",
    }
    assert all(j["next_run_time"] for j in data["jobs"])
