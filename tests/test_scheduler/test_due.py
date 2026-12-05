"""Which jobs are due on the athlete's clock: exactly once per local day across a switch (#288)."""

from datetime import UTC, date, datetime, time, timedelta

from mycoach.clock import Clock, TripZone
from mycoach.scheduler.due import DueRun, RunRecord, Slot, due_runs, slot_instants, week_of

HOME = "Europe/London"
SUN, MON = date(2026, 12, 6), date(2026, 12, 7)  # winter: London UTC+0

PLAN = Slot("weekly_plan", time(18), weekday=6)
SYNC = Slot("garmin_sync", time(6))
EARLY = Slot("early_job", time(3))


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def ran(slot: Slot, day: date, at: datetime) -> RunRecord:
    return RunRecord(slot.job, at, day, week_of(day))


def test_a_daily_slot_is_due_once_at_its_home_time() -> None:
    clock = Clock(HOME)

    assert due_runs([SYNC], clock, utc(2026, 12, 7, 5, 59), []) == []
    assert due_runs([SYNC], clock, utc(2026, 12, 7, 6, 0), []) == [
        DueRun("garmin_sync", MON, utc(2026, 12, 7, 6))
    ]
    done = [ran(SYNC, MON, utc(2026, 12, 7, 6, 0, 2))]
    assert due_runs([SYNC], clock, utc(2026, 12, 7, 6, 1), done) == []


def test_a_slot_follows_the_trip_clock() -> None:
    clock = Clock(HOME, [TripZone(MON, None, "Asia/Tokyo")])

    # 06:00 Tuesday in Tokyo is 21:00 Monday UTC.
    assert due_runs([SYNC], clock, utc(2026, 12, 7, 21, 0), []) == [
        DueRun("garmin_sync", date(2026, 12, 8), utc(2026, 12, 7, 21))
    ]


def test_flying_east_a_skipped_slot_is_caught_up_at_the_switch() -> None:
    # Tokyo 00:00 Monday = London 15:00 Sunday: Sunday 18:00 never happens on either clock.
    clock = Clock(HOME, [TripZone(MON, None, "Asia/Tokyo")])

    assert slot_instants(PLAN, SUN, clock) == [(utc(2026, 12, 6, 15), True)]
    assert due_runs([PLAN], clock, utc(2026, 12, 6, 15, 0), []) == [
        DueRun("weekly_plan", SUN, utc(2026, 12, 6, 15), caught_up=True)
    ]


def test_flying_west_a_repeated_slot_runs_once() -> None:
    # New York 00:00 Monday = London 05:00 Monday: Monday 00:00-05:00 happens twice.
    clock = Clock(HOME, [TripZone(MON, None, "America/New_York")])

    first, second = utc(2026, 12, 7, 3), utc(2026, 12, 7, 8)
    assert slot_instants(EARLY, MON, clock) == [(first, False), (second, False)]
    done = [ran(EARLY, MON, first + timedelta(seconds=5))]
    assert due_runs([EARLY], clock, second, done) == []
    # And a slot after the switch happens only on the new clock.
    assert slot_instants(SYNC, MON, clock) == [(utc(2026, 12, 7, 11), False)]


def test_coming_home_east_has_no_doubled_or_missing_jobs() -> None:
    # Back from New York: home midnight Monday 14th is New York 19:00 Sunday.
    clock = Clock(HOME, [TripZone(MON, date(2026, 12, 13), "America/New_York")])
    sunday, monday = date(2026, 12, 13), date(2026, 12, 14)

    assert slot_instants(SYNC, sunday, clock) == [(utc(2026, 12, 13, 11), False)]
    assert slot_instants(SYNC, monday, clock) == [(utc(2026, 12, 14, 6), False)]
    # Sunday 18:00 in New York (23:00 UTC) is still before the switch, so it happens.
    assert slot_instants(PLAN, sunday, clock) == [(utc(2026, 12, 13, 23), False)]
    # Sunday 20:00 never happens on either clock (New York stops at 19:00): caught up.
    late = Slot("late_job", time(20))
    assert slot_instants(late, sunday, clock) == [(utc(2026, 12, 14), True)]


def test_a_restart_late_in_the_day_does_not_replay_the_morning() -> None:
    clock = Clock(HOME)

    assert due_runs([SYNC], clock, utc(2026, 12, 7, 22), []) == []
    assert due_runs([SYNC], clock, utc(2026, 12, 7, 6, 59), []) != []


def test_a_manual_run_before_the_slot_does_not_stand_in_for_it() -> None:
    clock = Clock(HOME)
    manual = [ran(SYNC, MON, utc(2026, 12, 7, 5))]

    assert due_runs([SYNC], clock, utc(2026, 12, 7, 6), manual) != []


def test_a_weekly_slot_runs_once_per_week() -> None:
    clock = Clock(HOME)
    done = [ran(PLAN, SUN, utc(2026, 12, 6, 18, 0, 1))]

    assert due_runs([PLAN], clock, utc(2026, 12, 6, 18, 30), done) == []
    assert due_runs([PLAN], clock, utc(2026, 12, 13, 18), done) == [
        DueRun("weekly_plan", date(2026, 12, 13), utc(2026, 12, 13, 18))
    ]
