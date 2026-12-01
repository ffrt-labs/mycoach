"""``health.get_daily_vo2max``: one entry per day, oldest first, gaps kept (#200)."""

from datetime import date

from mycoach import health
from mycoach.models.health import DailyHealthSnapshot
from tests.conftest import test_session as db_session

ATHLETE = 1


async def _seed(*rows: tuple[int, date, float | None, str]) -> None:
    async with db_session() as session:
        for user_id, day, vo2, source in rows:
            session.add(
                DailyHealthSnapshot(
                    user_id=user_id, snapshot_date=day, vo2_max=vo2, data_source=source
                )
            )
        await session.commit()


async def test_returns_every_day_up_to_and_including_until_oldest_first() -> None:
    await _seed(
        (ATHLETE, date(2026, 11, 27), 46.0, "garmin"),
        (ATHLETE, date(2026, 11, 29), None, "garmin"),
        (ATHLETE, date(2026, 11, 30), 47.0, "garmin"),
        (ATHLETE, date(2026, 12, 1), 48.0, "garmin"),  # today: after ``until``, left out
        (ATHLETE, date(2026, 11, 26), 45.0, "garmin"),  # before the window
    )

    days = await health.get_daily_vo2max(ATHLETE, until=date(2026, 11, 30), days=4)

    assert days == [
        {"date": "2026-11-27", "vo2_max": 46.0},
        {"date": "2026-11-28", "vo2_max": None},
        {"date": "2026-11-29", "vo2_max": None},
        {"date": "2026-11-30", "vo2_max": 47.0},
    ]


async def test_a_day_with_several_sources_takes_the_reading_that_has_a_value() -> None:
    await _seed(
        (ATHLETE, date(2026, 11, 30), None, "manual"),
        (ATHLETE, date(2026, 11, 30), 47.0, "garmin"),
    )

    days = await health.get_daily_vo2max(ATHLETE, until=date(2026, 11, 30), days=1)

    assert days == [{"date": "2026-11-30", "vo2_max": 47.0}]


async def test_other_athletes_readings_are_not_read() -> None:
    await _seed((2, date(2026, 11, 30), 60.0, "garmin"))

    days = await health.get_daily_vo2max(ATHLETE, until=date(2026, 11, 30), days=1)

    assert days == [{"date": "2026-11-30", "vo2_max": None}]
