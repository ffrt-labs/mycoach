"""Resting HR as the briefing shows it: 7-day avg ending yesterday, trend, today (#201)."""

from datetime import date, timedelta

import pytest

from mycoach.coaching.resting_hr import (
    RestingHrSummary,
    load_resting_hr_summary,
    summarize_resting_hr,
)
from mycoach.models.health import DailyHealthSnapshot
from tests.conftest import test_session as db_session

YESTERDAY = date(2026, 11, 30)


def _days(previous: list[int | None], last: list[int | None]) -> list[dict[str, object]]:
    """14 days ending yesterday, oldest first: ``previous`` then ``last`` (7 each)."""
    values = previous + last
    start = YESTERDAY - timedelta(days=len(values) - 1)
    return [{"date": str(start + timedelta(days=i)), "resting_hr": v} for i, v in enumerate(values)]


def test_full_fourteen_days() -> None:
    daily = _days([50, 51, 52, 50, 51, 52, 51], [54, 53, 55, 54, 53, 55, 54])

    assert summarize_resting_hr(daily, today=56) == RestingHrSummary(
        avg_7d=54, prev_avg_7d=51, change=3, trend="up", today=56, elevated=False
    )


def test_fewer_than_four_readings_in_a_window_gives_no_average_and_no_trend() -> None:
    daily = _days([50, None, 52, None, None, 51, None], [54, 53, 55, 54, None, None, None])

    summary = summarize_resting_hr(daily, today=55)

    assert (summary.avg_7d, summary.prev_avg_7d) == (54, None)  # 3 readings: no average
    assert (summary.change, summary.trend) == (None, None)

    summary = summarize_resting_hr(_days([50] * 7, [54, 53, 55, None, None, None, None]), today=70)

    assert summary.avg_7d is None
    assert not summary.elevated  # no average, no signal


def test_average_rounds_half_up_over_the_days_with_a_reading() -> None:
    summary = summarize_resting_hr(_days([50] * 7, [54, 55, None, 54, 55, None, None]), today=None)

    assert summary.avg_7d == 55  # 54.5


@pytest.mark.parametrize(
    ("last", "change", "trend"),
    [
        (51, 1, "neutral"),
        (49, -1, "neutral"),
        (50, 0, "neutral"),
        (52, 2, "up"),
        (48, -2, "down"),
    ],
)
def test_a_change_of_one_bpm_or_less_is_neutral(last: int, change: int, trend: str) -> None:
    summary = summarize_resting_hr(_days([50] * 7, [last] * 7), today=None)

    assert (summary.change, summary.trend) == (change, trend)


@pytest.mark.parametrize(("today", "elevated"), [(59, True), (60, True), (58, False)])
def test_today_is_elevated_from_five_bpm_above_the_seven_day_average(
    today: int, elevated: bool
) -> None:
    summary = summarize_resting_hr(_days([50] * 7, [54] * 7), today=today)

    assert summary.elevated is elevated


def test_today_missing_is_not_elevated() -> None:
    summary = summarize_resting_hr(_days([50] * 7, [54] * 7), today=None)

    assert (summary.today, summary.elevated) == (None, False)


async def test_loader_reads_the_fourteen_days_before_today_and_today_lowest_source_wins() -> None:
    today = YESTERDAY + timedelta(days=1)
    async with db_session() as session:
        for i in range(1, 15):  # yesterday back: 50 in the previous week, 54 in the last
            day = today - timedelta(days=i)
            session.add(
                DailyHealthSnapshot(
                    user_id=1,
                    snapshot_date=day,
                    resting_hr=54 if i <= 7 else 50,
                    data_source="garmin",
                )
            )
        session.add(  # a second source on a last-week day, higher: ignored
            DailyHealthSnapshot(
                user_id=1, snapshot_date=YESTERDAY, resting_hr=70, data_source="manual"
            )
        )
        session.add(
            DailyHealthSnapshot(user_id=1, snapshot_date=today, resting_hr=61, data_source="manual")
        )
        session.add(
            DailyHealthSnapshot(user_id=1, snapshot_date=today, resting_hr=59, data_source="garmin")
        )
        await session.commit()

        summary = await load_resting_hr_summary(session, user_id=1, today=today)

    assert summary == RestingHrSummary(
        avg_7d=54, prev_avg_7d=50, change=4, trend="up", today=59, elevated=True
    )
