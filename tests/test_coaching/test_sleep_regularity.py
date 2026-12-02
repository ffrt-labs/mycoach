"""Sleep regularity as the briefing shows it: wake-time SD over the 7 nights ending last
night, bedtime SD as context (#202)."""

from datetime import date, timedelta

import pytest

from mycoach.coaching.sleep_regularity import summarize_sleep_regularity

LAST_NIGHT = date(2026, 12, 1)  # a Tuesday


def _nights(
    wakes: list[str | None], beds: list[str | None] | None = None
) -> list[dict[str, str | None]]:
    beds = beds or [None] * len(wakes)
    start = LAST_NIGHT - timedelta(days=len(wakes) - 1)
    return [
        {"date": str(start + timedelta(days=i)), "bed_time": bed, "wake_time": wake}
        for i, (bed, wake) in enumerate(zip(beds, wakes, strict=True))
    ]


def test_steady_wake_times_are_regular() -> None:
    summary = summarize_sleep_regularity(
        _nights(["06:30", "06:45", "07:00", "06:30", "06:45", "07:00", "06:45"])
    )

    assert summary.has_enough_data
    assert summary.nights_with_data == 7
    assert summary.wake_sd_minutes == 11
    assert summary.mean_wake_time == "06:45"
    assert summary.status == "regular"


def test_bedtimes_either_side_of_midnight_are_minutes_apart_not_hours() -> None:
    summary = summarize_sleep_regularity(
        _nights(
            ["07:00"] * 7,
            beds=["23:30", "00:30", "23:45", "00:15", "23:30", None, None],
        )
    )

    assert summary.bed_sd_minutes == 24


def test_a_mean_wake_time_across_midnight_stays_on_the_clock() -> None:
    summary = summarize_sleep_regularity(
        _nights(["23:50", "00:10", "23:50", "00:10", "23:50", "00:10", None])
    )

    assert summary.mean_wake_time == "00:00"
    assert summary.wake_sd_minutes == 10


@pytest.mark.parametrize(
    ("early", "late", "sd", "status"),
    [
        ("06:30", "07:30", 30, "regular"),
        ("06:15", "07:45", 45, "variable"),
        ("06:00", "08:00", 60, "variable"),
        ("05:30", "08:30", 90, "irregular"),
    ],
)
def test_the_wake_time_sd_sets_the_band(early: str, late: str, sd: int, status: str) -> None:
    summary = summarize_sleep_regularity(_nights([early, late] * 3 + [None]))

    assert summary.wake_sd_minutes == sd
    assert summary.status == status


def test_four_nights_of_wake_data_are_not_enough() -> None:
    summary = summarize_sleep_regularity(
        _nights(
            ["06:00", None, "09:00", None, "06:30", None, "10:00"],
            beds=["23:00", "23:10", "23:20", "23:30", "23:40", "23:50", "23:55"],
        )
    )

    assert not summary.has_enough_data
    assert summary.nights_with_data == 4
    assert summary.wake_sd_minutes is None
    assert summary.bed_sd_minutes is None
    assert summary.mean_wake_time is None
    assert summary.status is None


def test_bedtime_sd_needs_five_bed_times_of_its_own() -> None:
    summary = summarize_sleep_regularity(
        _nights(["07:00"] * 7, beds=["23:00", "23:30", None, None, None, "23:00", "23:30"])
    )

    assert summary.has_enough_data
    assert summary.bed_sd_minutes is None


def test_keeps_the_seven_nights_oldest_first_with_weekdays() -> None:
    summary = summarize_sleep_regularity(_nights(["06:30"] * 6 + [None], beds=["23:00"] * 7))

    assert [n.day for n in summary.nights] == [LAST_NIGHT - timedelta(days=6 - i) for i in range(7)]
    assert summary.nights[0].weekday == "Wed"
    assert summary.nights[-1].weekday == "Tue"
    assert (summary.nights[-1].bed_time, summary.nights[-1].wake_time) == ("23:00", None)


def test_expects_seven_nights() -> None:
    with pytest.raises(ValueError):
        summarize_sleep_regularity(_nights(["06:30"] * 6))
