"""Shown times are on the athlete's clock at that instant, tagged when not home time (#288)."""

from datetime import date, datetime

from mycoach.clock import Clock, TripZone, set_clock
from mycoach.main import app


def test_a_time_on_a_trip_is_shown_on_the_trip_clock_with_its_zone() -> None:
    set_clock(
        Clock("Europe/London", [TripZone(date(2026, 12, 7), date(2026, 12, 13), "Asia/Tokyo")])
    )
    stamp = app.state.templates.env.filters["localstamp"]

    # 22:00 UTC on the 8th is 07:00 on the 9th in Tokyo.
    assert stamp(datetime(2026, 12, 8, 22, 0), "%d %H:%M") == "09 07:00 JST"
    # Back home, a time is shown on home time without a tag.
    assert stamp(datetime(2026, 12, 20, 7, 0), "%d %H:%M") == "20 07:00"
