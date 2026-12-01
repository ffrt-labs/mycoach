"""``summarize_vo2max``: 8 weekly means ending yesterday, last 4 weeks vs the 4 before (#200)."""

from datetime import date, timedelta

import pytest

from mycoach.coaching.vo2max import summarize_vo2max

YESTERDAY = date(2026, 11, 30)  # a Monday


def _daily(weeks: list[list[float | None]]) -> list[dict]:
    """8 weeks of daily readings, oldest week first, ending yesterday."""
    values = [v for week in weeks for v in week]
    start = YESTERDAY - timedelta(days=len(values) - 1)
    return [{"date": str(start + timedelta(days=i)), "vo2_max": v} for i, v in enumerate(values)]


def _weekly(*means: float | None) -> list[list[float | None]]:
    """A week whose every day reads ``mean`` (or nothing)."""
    return [[m] * 7 for m in means]


def test_no_readings_means_no_data() -> None:
    summary = summarize_vo2max(_daily(_weekly(*[None] * 8)))

    assert not summary.has_data
    assert summary.latest is None
    assert summary.last_reading_on is None
    assert summary.trend is None
    assert [w.value for w in summary.weeks] == [None] * 8


def test_a_rise_of_more_than_one_unit_is_up() -> None:
    summary = summarize_vo2max(_daily(_weekly(44.0, 45.0, 45.0, 46.0, 46.5, 47.0, 47.0, 47.5)))

    assert summary.latest == 47.5
    assert summary.last_reading_on == YESTERDAY
    assert summary.previous_avg == 45.0
    assert summary.recent_avg == 47.0
    assert summary.change == 2.0
    assert summary.trend == "up"


def test_a_fall_of_more_than_one_unit_is_down() -> None:
    summary = summarize_vo2max(_daily(_weekly(48.0, 48.0, 47.5, 47.5, 46.0, 46.5, 46.0, 46.5)))

    assert (summary.previous_avg, summary.recent_avg) == (47.8, 46.3)
    assert summary.change == -1.5
    assert summary.trend == "down"


@pytest.mark.parametrize(("recent", "change"), [(46.0, 1.0), (44.0, -1.0), (45.4, 0.4)])
def test_a_change_of_one_unit_or_less_is_steady(recent: float, change: float) -> None:
    summary = summarize_vo2max(_daily(_weekly(45.0, 45.0, 45.0, 45.0, *[recent] * 4)))

    assert summary.change == change
    assert summary.trend == "steady"


def test_readings_in_only_one_half_give_the_latest_but_no_trend() -> None:
    summary = summarize_vo2max(_daily(_weekly(None, None, None, None, 46.0, 46.0, 47.0, None)))

    assert summary.has_data
    assert summary.latest == 47.0
    assert summary.last_reading_on == YESTERDAY - timedelta(days=7)
    assert summary.recent_avg is None
    assert summary.previous_avg is None
    assert summary.change is None
    assert summary.trend is None


def test_a_half_with_a_single_week_of_readings_gives_no_trend() -> None:
    summary = summarize_vo2max(_daily(_weekly(None, None, 44.0, None, 46.0, 46.0, 47.0, 47.0)))

    assert summary.trend is None
    assert summary.change is None


def test_a_week_is_the_mean_of_its_readings_and_a_week_without_any_has_no_value() -> None:
    sparse = [45.0, None, None, 46.0, None, None, 46.0]  # mean 45.666...
    summary = summarize_vo2max(
        _daily([sparse, [None] * 7, [44.0] + [None] * 6] + _weekly(45.0, 46.0, 46.0, 46.0, 46.0))
    )

    assert [w.value for w in summary.weeks] == [45.7, None, 44.0, 45.0, 46.0, 46.0, 46.0, 46.0]
    assert summary.previous_avg == 44.9  # (45.7 + 44.0 + 45.0) / 3
    assert summary.recent_avg == 46.0
    assert summary.change == 1.1
    assert summary.trend == "up"


def test_weeks_are_seven_day_blocks_ending_yesterday() -> None:
    summary = summarize_vo2max(_daily(_weekly(*[45.0] * 8)))

    assert len(summary.weeks) == 8
    assert summary.weeks[-1].end == YESTERDAY
    assert summary.weeks[-1].start == YESTERDAY - timedelta(days=6)
    assert summary.weeks[0].start == YESTERDAY - timedelta(days=55)
    assert summary.weeks[-1].label == "30 Nov"


def test_anything_but_56_days_is_refused() -> None:
    """Weeks must end yesterday: a short list would shift every boundary."""
    with pytest.raises(ValueError, match="expected 56 days"):
        summarize_vo2max(_daily(_weekly(*[45.0] * 7)))
