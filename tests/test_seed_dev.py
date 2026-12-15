"""The dev seed (#304): a realistic athlete for a fresh dev-safe database."""

from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient

from mycoach import health
from mycoach.clock import current_clock
from mycoach.sources.garmin import GarminSource
from mycoach.tools import seed_dev


@pytest.fixture
def dev_safe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """MYCOACH_ENV=dev-safe with no real credential in the environment."""
    for name in ("MYCOACH_OPENROUTER_API_KEY", "MYCOACH_LLM_PROVIDER", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MYCOACH_ENV", "dev-safe")
    return tmp_path


async def _shape(client: AsyncClient) -> dict[str, int]:
    """What the seeded athlete looks like through the API."""
    activities = (await client.get("/api/activities", params={"per_page": 100})).json()
    gym = [a for a in activities["items"] if a["sport"] == "gym"]
    return {
        "health_days": len((await client.get("/api/health/trends", params={"days": 60})).json()),
        "activities": activities["total"],
        "gym_sessions": len(gym),
        "gym_sets": sum(len(a["gym_details"]) for a in gym),
    }


async def test_seeds_one_athlete_with_about_30_days(dev_safe: Path, client: AsyncClient) -> None:
    await seed_dev.seed()

    profile = await client.get("/api/profile")
    assert profile.status_code == 200
    assert profile.json()["id"] == 1

    shape = await _shape(client)
    assert 28 <= shape["health_days"] <= 31
    assert shape["gym_sessions"] >= 6
    assert shape["gym_sets"] >= shape["gym_sessions"] * 3
    assert shape["activities"] > shape["gym_sessions"]  # cardio from Garmin too

    routine = (await client.get("/api/routines/active")).json()
    assert routine is not None and len(routine["days"]) >= 2
    assert (await client.get("/api/availability/default")).json()


async def test_seeding_twice_adds_nothing(dev_safe: Path, client: AsyncClient) -> None:
    await seed_dev.seed()
    first = await _shape(client)

    again = await seed_dev.seed()

    assert await _shape(client) == first
    assert again.gym_sessions_created == 0
    assert again.activities_created == 0
    assert again.coaching_runs == 0


async def test_a_plain_briefing_generates_on_the_seeded_athlete(
    dev_safe: Path, client: AsyncClient
) -> None:
    """Today has recovery data, so the briefing needs no ``force`` (it is a 422 unseeded)."""
    await seed_dev.seed()

    generated = await client.post("/api/coaching/today/generate")

    assert generated.status_code == 200, generated.text


async def test_the_pages_have_coaching_to_show(dev_safe: Path, client: AsyncClient) -> None:
    summary = await seed_dev.seed()
    assert summary.coaching_runs == 4  # two plans, a recap, a post-workout analysis

    assert (await client.get("/api/coaching/weekly-recap")).status_code == 200
    plan = (await client.get("/plan")).text
    assert "Upper" in plan or "Lower" in plan
    gym = (await client.get("/api/activities", params={"sport": "gym", "per_page": 1})).json()
    analysis = await client.get(f"/api/activities/{gym['items'][0]['external_id']}/analysis")
    assert analysis.status_code == 200
    assert (await client.get(f"/insights/{analysis.json()['id']}")).status_code == 200


async def test_a_dev_safe_garmin_sync_over_the_seeded_days_adds_nothing(
    dev_safe: Path, client: AsyncClient
) -> None:
    """The seed's Garmin data is the dev-safe sync's: same generator, same ids (#303, #304)."""
    summary = await seed_dev.seed()
    first_day = current_clock().today() - timedelta(days=seed_dev.HISTORY_DAYS - 1)
    source = GarminSource()
    assert source.is_fake

    synced = await health.sync_garmin(
        summary.athlete_id, source, since=datetime.combine(first_day, time())
    )

    assert not synced.result.errors
    assert synced.result.activities_created == 0
    assert synced.result.health_snapshots_created == 0


async def test_garmin_cardio_falls_on_the_seeded_availability(
    dev_safe: Path, client: AsyncClient
) -> None:
    """Swims on swim days, runs on run days, gym sessions (from the Logger) on gym days."""
    await seed_dev.seed()
    standing = {
        a["day_of_week"]: a["sport"] for a in (await client.get("/api/availability/default")).json()
    }
    activities = (await client.get("/api/activities", params={"per_page": 100})).json()

    by_weekday: dict[int, set[str]] = {}
    for activity in activities["items"]:
        weekday = date.fromisoformat(activity["start_time"][:10]).weekday()
        by_weekday.setdefault(weekday, set()).add(activity["sport"])

    assert by_weekday == {weekday: {sport} for weekday, sport in standing.items()}


async def test_the_seeded_plan_has_a_designed_session_on_every_cardio_day(
    dev_safe: Path, client: AsyncClient
) -> None:
    """The fake cardio plan covers the seeded swim and run days, so no slot falls back to the
    "LLM did not generate a session" placeholder."""
    await seed_dev.seed()

    plan = (await client.get("/api/plans/current")).json()

    cardio = [s for s in plan["sessions"] if s["track"] == "cardio"]
    assert sorted((s["day_of_week"], s["sport"]) for s in cardio) == [
        (1, "swimming"),
        (2, "running"),
        (5, "running"),
    ]
    for planned in cardio:
        assert planned["duration_minutes"], planned
        assert planned["notes"] != "LLM did not generate a session for this slot.", planned
    assert "LLM did not generate" not in (await client.get("/plan")).text


@pytest.mark.parametrize("env", ["development", "production"])
async def test_refuses_outside_dev_safe_and_test(
    monkeypatch: pytest.MonkeyPatch, client: AsyncClient, env: str
) -> None:
    monkeypatch.setenv("MYCOACH_ENV", env)

    with pytest.raises(seed_dev.SeedRefusedError):
        await seed_dev.seed()
    assert seed_dev.main([]) == 2
    assert (await client.get("/api/profile")).status_code == 404


async def test_runs_in_test(monkeypatch: pytest.MonkeyPatch, client: AsyncClient) -> None:
    monkeypatch.setenv("MYCOACH_ENV", "test")

    await seed_dev.seed()

    assert (await client.get("/api/profile")).status_code == 200
