"""The Strength test summary: what grip, dead hang and carry readings show (#207).

Pure computation over ``mycoach.health.list_strength_tests`` dicts. Code produces every
number (spec #191). Grip is the best hand of a reading, as in Leong 2015.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from mycoach.coaching.body import when_text
from mycoach.localtime import local_day, local_today

STRENGTH_TEST_DUE_DAYS = 90
"""A test with no reading for 90+ days (or none ever) is due."""


@dataclass(frozen=True)
class StrengthTestSummary:
    """One test (grip, dead hang or carry) across the athlete's readings. ``latest`` is
    None when that test was never recorded."""

    name: str
    unit: str
    latest: float | None = None
    measured_on: date | None = None
    days_ago: int | None = None
    when: str | None = None
    change: float | None = None
    """Latest minus this test's previous reading; None with fewer than two."""
    due: bool = True
    duration_s: float | None = None
    """The carry only: how long the latest load was carried."""
    duration_change_s: float | None = None
    """The carry only: latest duration minus the previous carry's. Shown next to the load
    change, so a longer carry at the same load reads as progress and a heavier, much
    shorter one doesn't hide."""


@dataclass(frozen=True)
class StrengthSummary:
    grip: StrengthTestSummary
    dead_hang: StrengthTestSummary
    carry: StrengthTestSummary

    @property
    def tests(self) -> tuple[StrengthTestSummary, ...]:
        return (self.grip, self.dead_hang, self.carry)


def _grip(row: dict[str, Any]) -> float | None:
    hands = [row[k] for k in ("grip_left_kg", "grip_right_kg") if row.get(k) is not None]
    return max(hands) if hands else None


def _summarize_test(
    name: str,
    unit: str,
    rows: list[dict[str, Any]],
    value: Callable[[dict[str, Any]], float | None],
    today: date,
    tz: ZoneInfo,
    *,
    duration: Callable[[dict[str, Any]], float | None] = lambda _row: None,
) -> StrengthTestSummary:
    """``rows`` are newest first; only the ones with a value for this test count."""
    readings = [(row, v) for row in rows if (v := value(row)) is not None]
    if not readings:
        return StrengthTestSummary(name=name, unit=unit)
    (latest_row, latest), previous = readings[0], readings[1:2]
    measured_on = local_day(latest_row["measured_at"], tz)
    days_ago = (today - measured_on).days
    latest_duration = duration(latest_row)
    previous_duration = duration(previous[0][0]) if previous else None
    return StrengthTestSummary(
        name=name,
        unit=unit,
        latest=float(latest),
        measured_on=measured_on,
        days_ago=days_ago,
        when=when_text(measured_on, today),
        change=float(latest) - float(previous[0][1]) if previous else None,
        due=days_ago >= STRENGTH_TEST_DUE_DAYS,
        duration_s=latest_duration,
        duration_change_s=(
            latest_duration - previous_duration
            if latest_duration is not None and previous_duration is not None
            else None
        ),
    )


def summarize_strength(
    readings: list[dict[str, Any]], *, now: datetime, tz: ZoneInfo
) -> StrengthSummary:
    """Summarise the athlete's Strength tests as of ``now`` (aware), in local days of ``tz``.

    ``readings`` should cover each test's last two readings; their order does not matter.
    """
    today = local_today(tz, now)
    rows = sorted(readings, key=lambda r: str(r["measured_at"]), reverse=True)
    return StrengthSummary(
        grip=_summarize_test("Grip", "kg", rows, _grip, today, tz),
        dead_hang=_summarize_test(
            "Dead hang", "s", rows, lambda r: r.get("dead_hang_s"), today, tz
        ),
        carry=_summarize_test(
            "Farmer's carry",
            "kg",
            rows,
            lambda r: r.get("carry_load_kg"),
            today,
            tz,
            duration=lambda r: r.get("carry_duration_s"),
        ),
    )
