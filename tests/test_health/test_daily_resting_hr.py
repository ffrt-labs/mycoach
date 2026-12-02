"""``health.get_daily_resting_hr``: one entry per day, oldest first, gaps kept (#201)."""

from datetime import date

from mycoach import health
from mycoach.models.health import DailyHealthSnapshot
from tests.conftest import test_session as db_session

ATHLETE = 1


async def _seed(*rows: tuple[int, date, int | None, str]) -> None:
    async with db_session() as session:
        for user_id, day, rhr, source in rows:
            session.add(
                DailyHealthSnapshot(
                    user_id=user_id, snapshot_date=day, resting_hr=rhr, data_source=source
                )
            )
        await session.commit()


async def test_returns_every_day_up_to_and_including_until_oldest_first() -> None:
    await _seed(
        (ATHLETE, date(2026, 11, 27), 52, "garmin"),
        (ATHLETE, date(2026, 11, 29), None, "garmin"),
        (ATHLETE, date(2026, 11, 30), 55, "garmin"),
        (ATHLETE, date(2026, 12, 1), 60, "garmin"),  # after ``until``, left out
        (ATHLETE, date(2026, 11, 26), 50, "garmin"),  # before the window
    )

    days = await health.get_daily_resting_hr(ATHLETE, until=date(2026, 11, 30), days=4)

    assert days == [
        {"date": "2026-11-27", "resting_hr": 52},
        {"date": "2026-11-28", "resting_hr": None},
        {"date": "2026-11-29", "resting_hr": None},
        {"date": "2026-11-30", "resting_hr": 55},
    ]


async def test_a_day_with_several_sources_takes_the_lowest_reading() -> None:
    await _seed(
        (ATHLETE, date(2026, 11, 30), 58, "manual"),
        (ATHLETE, date(2026, 11, 30), 54, "garmin"),
        (ATHLETE, date(2026, 11, 30), None, "other"),
    )

    days = await health.get_daily_resting_hr(ATHLETE, until=date(2026, 11, 30), days=1)

    assert days == [{"date": "2026-11-30", "resting_hr": 54}]


async def test_other_athletes_readings_are_not_read() -> None:
    await _seed((2, date(2026, 11, 30), 48, "garmin"))

    days = await health.get_daily_resting_hr(ATHLETE, until=date(2026, 11, 30), days=1)

    assert days == [{"date": "2026-11-30", "resting_hr": None}]
