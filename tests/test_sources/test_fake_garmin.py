"""A Garmin sync in dev-safe (#303): synthetic data through the real mappers, no Garmin."""

import socket
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from mycoach.clock import current_clock
from mycoach.main import app
from mycoach.sources.garmin.synthetic import synthetic_garmin_activities, synthetic_garmin_day
from tests.conftest import test_engine
from tests.conftest import test_session as app_session


@pytest.fixture
async def dev_safe_app(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, client: AsyncClient
) -> AsyncIterator[AsyncClient]:
    """The app booted in dev-safe, on the test database, with no Garmin credentials."""
    for name in ("MYCOACH_OPENROUTER_API_KEY", "MYCOACH_LLM_PROVIDER", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MYCOACH_ENV", "dev-safe")
    monkeypatch.setattr("mycoach.main.engine", test_engine)
    monkeypatch.setattr("mycoach.main.async_session", app_session)
    async with app.router.lifespan_context(app):
        yield client


async def _sync(client: AsyncClient) -> dict[str, Any]:
    response = await client.post("/api/sources/sync/garmin", params={"days": 14})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


class TestDevSafeSync:
    async def test_synthetic_data_shows_up_on_the_pages(self, dev_safe_app: AsyncClient) -> None:
        result = await _sync(dev_safe_app)

        assert result["errors"] == []
        assert result["health_snapshots_created"] == 15  # 14 days back, and today
        assert result["activities_created"] > 0

        today = current_clock().today()
        resting_hr = synthetic_garmin_day(today).stats["restingHeartRate"]
        dashboard = await dev_safe_app.get("/")
        assert f'{resting_hr}<span class="text-[18px] text-zinc-500">bpm</span>' in dashboard.text

        history = await dev_safe_app.get("/history")
        assert "Synthetic Pool Swim" in history.text

    async def test_the_briefing_generates_from_synced_data_without_force(
        self, dev_safe_app: AsyncClient
    ) -> None:
        await _sync(dev_safe_app)

        generated = await dev_safe_app.post("/api/coaching/today/generate")

        assert generated.status_code == 200, generated.text

    async def test_makes_no_garmin_login_token_read_or_network_call(
        self, dev_safe_app: AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """conftest already makes constructing ``garminconnect.Garmin`` raise."""

        def no_network(*args: object, **kwargs: object) -> None:
            raise AssertionError("dev-safe Garmin sync opened a network connection")

        def no_token_lock(*args: object, **kwargs: object) -> None:
            raise AssertionError("dev-safe Garmin sync touched the token store")

        monkeypatch.setattr(socket.socket, "connect", no_network)
        monkeypatch.setattr("mycoach.sources.garmin.client._token_lock", no_token_lock)

        result = await _sync(dev_safe_app)

        assert result["errors"] == []
        assert not (tmp_path / "garmin_tokens").exists()

    async def test_re_running_the_sync_is_idempotent(self, dev_safe_app: AsyncClient) -> None:
        first = await _sync(dev_safe_app)
        history_before = (await dev_safe_app.get("/history")).text

        second = await _sync(dev_safe_app)

        assert second["activities_created"] == 0
        assert second["activities_skipped"] == first["activities_created"]
        assert second["health_snapshots_created"] == 0
        assert second["health_snapshots_updated"] == first["health_snapshots_created"]
        assert (await dev_safe_app.get("/history")).text == history_before


class TestSyntheticGenerator:
    def test_the_same_day_always_gives_the_same_data(self) -> None:
        day = date(2026, 3, 9)
        assert synthetic_garmin_day(day) == synthetic_garmin_day(day)
        assert synthetic_garmin_activities(day, day) == synthetic_garmin_activities(day, day)

    def test_days_differ(self) -> None:
        assert synthetic_garmin_day(date(2026, 3, 9)) != synthetic_garmin_day(date(2026, 3, 10))

    def test_a_week_holds_the_seeded_athletes_cardio(self) -> None:
        """Tuesday swim, Wednesday and Saturday runs: the seed's standing availability. The
        gym days (Monday, Thursday) come from the Logger, so Garmin records no strength."""
        week = synthetic_garmin_activities(date(2026, 3, 9), date(2026, 3, 15))  # Mon-Sun
        by_weekday = {
            date.fromisoformat(a["startTimeLocal"][:10]).weekday(): a["activityType"]["typeKey"]
            for a in week
        }
        assert by_weekday == {1: "lap_swimming", 2: "running", 5: "running"}
        assert len({a["activityId"] for a in week}) == len(week)
