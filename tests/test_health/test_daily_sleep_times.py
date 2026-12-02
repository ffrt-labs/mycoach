"""``health.get_daily_sleep_times``: each night's local bed and wake time, oldest first,
gaps kept (#202)."""

import json
from datetime import UTC, date, datetime

from mycoach import health
from mycoach.models.health import DailyHealthSnapshot
from tests.conftest import test_session as db_session

ATHLETE = 1


def _local_ms(day: date, hhmm: str) -> int:
    """Garmin's ``*TimestampLocal``: the local wall clock written as UTC epoch ms."""
    hour, minute = map(int, hhmm.split(":"))
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC).timestamp() * 1000)


def _sleep_payload(day: date, bed: str | None, wake: str | None) -> str:
    dto: dict[str, int] = {}
    if bed is not None:
        dto["sleepStartTimestampLocal"] = _local_ms(day, bed)
    if wake is not None:
        dto["sleepEndTimestampLocal"] = _local_ms(day, wake)
    return json.dumps({"sleep": {"dailySleepDTO": dto}})


async def _seed(*rows: tuple[int, date, str | None] | tuple[int, date, str | None, str]) -> None:
    async with db_session() as session:
        for user_id, day, raw, *source in rows:
            session.add(
                DailyHealthSnapshot(
                    user_id=user_id,
                    snapshot_date=day,
                    raw_data=raw,
                    data_source=source[0] if source else "garmin",
                )
            )
        await session.commit()


async def test_returns_every_day_with_bed_and_wake_times_oldest_first() -> None:
    await _seed(
        (ATHLETE, date(2026, 11, 27), _sleep_payload(date(2026, 11, 26), "23:40", "06:55")),
        (ATHLETE, date(2026, 11, 29), _sleep_payload(date(2026, 11, 29), "00:20", "07:10")),
        (ATHLETE, date(2026, 11, 30), _sleep_payload(date(2026, 11, 29), None, "06:30")),
        (ATHLETE, date(2026, 12, 1), _sleep_payload(date(2026, 12, 1), "22:00", "06:00")),
        (ATHLETE, date(2026, 11, 26), _sleep_payload(date(2026, 11, 26), "22:00", "06:00")),
    )

    nights = await health.get_daily_sleep_times(ATHLETE, until=date(2026, 11, 30), days=4)

    assert nights == [
        {"date": "2026-11-27", "bed_time": "23:40", "wake_time": "06:55"},
        {"date": "2026-11-28", "bed_time": None, "wake_time": None},
        {"date": "2026-11-29", "bed_time": "00:20", "wake_time": "07:10"},
        {"date": "2026-11-30", "bed_time": None, "wake_time": "06:30"},
    ]


async def test_defaults_to_a_seven_day_window() -> None:
    nights = await health.get_daily_sleep_times(ATHLETE, until=date(2026, 11, 30))

    assert [n["date"] for n in nights] == [f"2026-11-{d}" for d in range(24, 31)]
    assert all(n["bed_time"] is None and n["wake_time"] is None for n in nights)


async def test_a_missing_or_malformed_payload_reads_as_no_times() -> None:
    await _seed(
        (ATHLETE, date(2026, 11, 28), None),
        (ATHLETE, date(2026, 11, 29), "not json"),
        (
            ATHLETE,
            date(2026, 11, 30),
            json.dumps({"sleep": {"dailySleepDTO": {"sleepStartTimestampLocal": "x"}}}),
        ),
    )

    nights = await health.get_daily_sleep_times(ATHLETE, until=date(2026, 11, 30), days=3)

    assert [(n["bed_time"], n["wake_time"]) for n in nights] == [(None, None)] * 3


async def test_a_day_with_several_sources_takes_the_one_that_has_times() -> None:
    await _seed(
        (ATHLETE, date(2026, 11, 30), json.dumps({"steps": 9000}), "manual"),
        (ATHLETE, date(2026, 11, 30), _sleep_payload(date(2026, 11, 29), "23:15", "06:45")),
    )

    nights = await health.get_daily_sleep_times(ATHLETE, until=date(2026, 11, 30), days=1)

    assert nights == [{"date": "2026-11-30", "bed_time": "23:15", "wake_time": "06:45"}]


async def test_other_athletes_nights_are_not_read() -> None:
    await _seed((2, date(2026, 11, 30), _sleep_payload(date(2026, 11, 29), "23:00", "07:00")))

    nights = await health.get_daily_sleep_times(ATHLETE, until=date(2026, 11, 30), days=1)

    assert nights == [{"date": "2026-11-30", "bed_time": None, "wake_time": None}]
