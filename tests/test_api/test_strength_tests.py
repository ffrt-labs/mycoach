"""The Strength tests API under /api/body: log, list, delete (ticket #207)."""

from datetime import datetime

import pytest
from httpx import AsyncClient

from mycoach import health
from mycoach.models.user import User
from tests.conftest import test_session

URL = "/api/body/strength-tests"


async def _create_user() -> None:
    async with test_session() as session:
        session.add(User(id=1, name="Test User", email="test@example.com"))
        await session.commit()


async def test_a_dead_hang_alone_is_a_reading(client: AsyncClient) -> None:
    await _create_user()

    resp = await client.post(URL, json={"measured_at": "2026-11-12T07:05", "dead_hang_s": 65})

    assert resp.status_code == 201
    listed = (await client.get(URL)).json()
    assert [(r["id"], r["dead_hang_s"], r["grip_left_kg"]) for r in listed] == [
        (resp.json()["id"], 65.0, None)
    ]


async def test_every_test_and_a_note_round_trip_with_local_time_stored_as_utc(
    client: AsyncClient,
) -> None:
    # Europe/London is on BST (UTC+1) in July.
    await _create_user()

    await client.post(
        URL,
        json={
            "measured_at": "2026-07-10T08:00",
            "grip_left_kg": 44,
            "grip_right_kg": 47.5,
            "carry_load_kg": 64,
            "carry_duration_s": 60,
            "note": "  fresh  ",
        },
    )

    [row] = await health.list_strength_tests(1)
    assert row["measured_at"] == "2026-07-10 07:00:00"
    assert (row["grip_left_kg"], row["grip_right_kg"]) == (44.0, 47.5)
    assert (row["carry_load_kg"], row["carry_duration_s"]) == (64.0, 60.0)
    assert row["note"] == "fresh"


@pytest.mark.parametrize(
    "body",
    [
        {"note": "nothing measured"},
        {"carry_load_kg": 64},
        {"carry_duration_s": 60},
        {"grip_left_kg": 0},
        {"dead_hang_s": -5},
        {"grip_right_kg": 151},
        {"dead_hang_s": 1801},
        {"carry_load_kg": 401, "carry_duration_s": 60},
        {"carry_load_kg": 64, "carry_duration_s": 1801},
    ],
    ids=[
        "empty", "load-without-duration", "duration-without-load", "zero-grip",
        "negative-hang", "grip-over-150", "hang-over-1800", "load-over-400",
        "duration-over-1800",
    ],
)  # fmt: skip
async def test_an_empty_half_or_implausible_reading_is_refused(
    client: AsyncClient, body: dict[str, object]
) -> None:
    await _create_user()

    resp = await client.post(URL, json=body)

    assert resp.status_code == 422
    assert (await client.get(URL)).json() == []


async def test_the_limits_themselves_are_accepted(client: AsyncClient) -> None:
    await _create_user()

    resp = await client.post(
        URL,
        json={"grip_left_kg": 150, "dead_hang_s": 1800, "carry_load_kg": 400,
              "carry_duration_s": 1800},
    )  # fmt: skip

    assert resp.status_code == 201


async def test_delete_removes_the_reading(client: AsyncClient) -> None:
    await _create_user()
    created = (await client.post(URL, json={"dead_hang_s": 65})).json()

    resp = await client.delete(f"{URL}/{created['id']}")

    assert resp.status_code == 204
    assert (await client.get(URL)).json() == []


async def test_deleting_an_unknown_or_another_athletes_reading_is_404(
    client: AsyncClient,
) -> None:
    await _create_user()
    theirs = await health.record_strength_test(
        2, measured_at=datetime(2026, 11, 10, 7, 0), dead_hang_s=65.0
    )

    assert (await client.delete(f"{URL}/{theirs.id}")).status_code == 404
    assert (await client.delete(f"{URL}/{theirs.id + 100}")).status_code == 404
    assert len(await health.list_strength_tests(2)) == 1
