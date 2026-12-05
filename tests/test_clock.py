"""The athlete's clock: home, or a trip's time zone on the trip's days (#288)."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from mycoach.clock import Clock, TripZone, is_valid_zone, shift_hours, zones_conflict

HOME = "Europe/London"
MON = date(2026, 12, 7)  # winter: London UTC+0, Tokyo +9, New York -5


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_without_trips_the_clock_is_home() -> None:
    clock = Clock(HOME)

    assert clock.zone_at(utc(2026, 7, 1, 23, 30)).key == HOME
    assert clock.today(utc(2026, 7, 1, 23, 30)) == date(2026, 7, 2)  # BST
    assert clock.switches == []


def test_a_trip_switches_at_destination_midnight_and_back_at_home_midnight() -> None:
    clock = Clock(HOME, [TripZone(MON, date(2026, 12, 13), "Asia/Tokyo")])

    # Tokyo 00:00 Monday is 15:00 Sunday in London: the switch.
    assert clock.zone_at(utc(2026, 12, 6, 14, 59)).key == HOME
    assert clock.zone_at(utc(2026, 12, 6, 15, 0)).key == "Asia/Tokyo"
    assert clock.today(utc(2026, 12, 6, 15, 0)) == MON
    # Home midnight after the last trip day (Sunday 13th) switches back.
    assert clock.zone_at(utc(2026, 12, 13, 23, 59)).key == "Asia/Tokyo"
    assert clock.zone_at(utc(2026, 12, 14, 0, 0)).key == HOME
    assert [s.at for s in clock.switches] == [utc(2026, 12, 6, 15), utc(2026, 12, 14)]


def test_an_open_trip_keeps_the_destination_clock() -> None:
    clock = Clock(HOME, [TripZone(MON, None, "America/New_York")])

    assert clock.zone_at(utc(2027, 3, 1)).key == "America/New_York"


def test_consecutive_trips_switch_at_the_next_trips_midnight() -> None:
    clock = Clock(
        HOME,
        [
            TripZone(MON, date(2026, 12, 9), "America/New_York"),
            TripZone(date(2026, 12, 10), date(2026, 12, 13), "America/Los_Angeles"),
        ],
    )

    # Los Angeles 00:00 Thursday is 08:00 UTC; New York's clock runs until then.
    assert clock.zone_at(utc(2026, 12, 10, 7, 59)).key == "America/New_York"
    assert clock.zone_at(utc(2026, 12, 10, 8, 0)).key == "America/Los_Angeles"
    assert len(clock.switches) == 3


def test_a_trip_without_a_zone_is_home_time() -> None:
    assert Clock(HOME).zone_tag(utc(2026, 12, 8)) == ""
    clock = Clock(HOME, [TripZone(MON, None, "Asia/Tokyo")])
    assert clock.zone_tag(utc(2026, 12, 8)) == " JST"


def test_the_shift_is_per_day_and_follows_dst() -> None:
    # The US changes clocks on 8 March 2026, the UK on 29 March.
    assert shift_hours("America/New_York", HOME, date(2026, 3, 1)) == -5
    assert shift_hours("America/New_York", HOME, date(2026, 3, 15)) == -4
    assert shift_hours("America/New_York", HOME, date(2026, 4, 1)) == -5
    assert shift_hours("Asia/Kolkata", HOME, date(2026, 1, 1)) == 5.5


def test_overlapping_trips_conflict_only_on_different_offsets() -> None:
    ny = TripZone(MON, date(2026, 12, 10), "America/New_York")
    tokyo = TripZone(date(2026, 12, 10), date(2026, 12, 12), "Asia/Tokyo")
    toronto = TripZone(date(2026, 12, 9), None, "America/Toronto")
    next_door = TripZone(date(2026, 12, 11), None, "Asia/Tokyo")

    assert zones_conflict(ny, tokyo)
    assert not zones_conflict(ny, toronto)
    assert not zones_conflict(ny, next_door)


def test_zone_names_are_validated() -> None:
    assert is_valid_zone("Asia/Tokyo")
    assert not is_valid_zone("Asia/Tokio")
    assert not is_valid_zone("+9")


def test_wall_time_input_is_read_on_the_clock_in_effect() -> None:
    clock = Clock(HOME, [TripZone(date(2020, 1, 1), None, "Asia/Tokyo")])
    wall = datetime(2026, 12, 8, 7, 0)

    assert clock.to_utc(wall) == datetime(2026, 12, 7, 22, 0)
    assert clock.local(utc(2026, 12, 7, 22)).tzinfo == ZoneInfo("Asia/Tokyo")


def test_zone_choices_label_cities_with_their_offset() -> None:
    from mycoach.clock import zone_choices

    choices = dict(zone_choices(date(2026, 12, 7)))

    assert choices["Asia/Tokyo"] == "Tokyo — Asia (UTC+9)"
    assert choices["Asia/Kolkata"] == "Kolkata — Asia (UTC+5:30)"
    assert choices["America/New_York"] == "New York — America (UTC-5)"
    assert "US/Eastern" not in choices
