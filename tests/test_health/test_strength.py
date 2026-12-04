"""Strength tests through the health module (ticket #207).

A Strength test is an Observed health fact the athlete enters on the Body page: recorded
through a health command, read back through a health query, as plain data.
"""

from datetime import datetime

import pytest

from mycoach import health

ATHLETE = 1


async def test_a_recorded_strength_test_reads_back_newest_first() -> None:
    await health.record_strength_test(
        ATHLETE, measured_at=datetime(2026, 11, 10, 7, 0), dead_hang_s=65.0
    )
    await health.record_strength_test(
        ATHLETE,
        measured_at=datetime(2026, 11, 12, 7, 5),
        grip_left_kg=44.0,
        grip_right_kg=47.5,
        carry_load_kg=64.0,
        carry_duration_s=60.0,
        note="fresh",
    )

    rows = await health.list_strength_tests(ATHLETE)

    assert [
        (r["measured_at"], r["grip_left_kg"], r["grip_right_kg"], r["dead_hang_s"],
         r["carry_load_kg"], r["carry_duration_s"], r["note"])
        for r in rows
    ] == [
        ("2026-11-12 07:05:00", 44.0, 47.5, None, 64.0, 60.0, "fresh"),
        ("2026-11-10 07:00:00", None, None, 65.0, None, None, None),
    ]  # fmt: skip


@pytest.mark.parametrize(
    "values",
    [{}, {"carry_load_kg": 60.0}, {"carry_duration_s": 60.0}],
    ids=["empty", "load-without-duration", "duration-without-load"],
)
async def test_an_empty_reading_or_a_half_carry_is_refused(values: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        await health.record_strength_test(
            ATHLETE, measured_at=datetime(2026, 11, 10, 7, 0), **values
        )

    assert await health.list_strength_tests(ATHLETE) == []


async def test_a_delete_removes_only_the_athletes_own_reading() -> None:
    recorded = await health.record_strength_test(
        ATHLETE, measured_at=datetime(2026, 11, 10, 7, 0), dead_hang_s=65.0
    )

    assert await health.delete_strength_test(2, recorded.id) is None
    assert await health.delete_strength_test(ATHLETE, recorded.id + 1) is None
    assert await health.delete_strength_test(ATHLETE, recorded.id) is not None
    assert await health.list_strength_tests(ATHLETE) == []


async def test_the_list_is_bounded_by_since_and_limit() -> None:
    for day in (1, 2, 3):
        await health.record_strength_test(
            ATHLETE, measured_at=datetime(2026, 11, day, 7, 0), dead_hang_s=60.0 + day
        )

    since = await health.list_strength_tests(ATHLETE, since=datetime(2026, 11, 2))
    limited = await health.list_strength_tests(ATHLETE, limit=1)

    assert [r["dead_hang_s"] for r in since] == [63.0, 62.0]
    assert [r["dead_hang_s"] for r in limited] == [63.0]


@pytest.mark.parametrize(
    "values",
    [
        {"grip_left_kg": 0.0},
        {"grip_right_kg": 150.5},
        {"dead_hang_s": -1.0},
        {"dead_hang_s": 1800.5},
        {"carry_load_kg": 400.5, "carry_duration_s": 60.0},
        {"carry_load_kg": 64.0, "carry_duration_s": 1800.5},
    ],
    ids=["zero-grip", "grip-over-150", "negative-hang", "hang-over-1800", "load-over-400",
         "duration-over-1800"],
)  # fmt: skip
async def test_a_non_positive_or_implausible_value_is_refused(values: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        await health.record_strength_test(
            ATHLETE, measured_at=datetime(2026, 11, 10, 7, 0), **values
        )

    assert await health.list_strength_tests(ATHLETE) == []


async def test_the_limits_themselves_are_plausible() -> None:
    await health.record_strength_test(
        ATHLETE,
        measured_at=datetime(2026, 11, 10, 7, 0),
        grip_left_kg=150.0,
        dead_hang_s=1800.0,
        carry_load_kg=400.0,
        carry_duration_s=1800.0,
    )

    assert len(await health.list_strength_tests(ATHLETE)) == 1
