"""The athlete's clock: home time, or a trip's time zone while travelling (#288).

``settings.timezone`` is home. A Travel episode with a ``timezone`` puts the athlete on
the destination's clock for its days, and everything that asks "what time is it for the
athlete?" (the scheduler's send times, "today", the briefing window, displayed times)
asks this module.

Trip days are destination days. The clock switches at **midnight on the clock being
entered**: destination midnight at the start of ``started_on``, then home midnight (or
the next trip's midnight) after ``ended_on``. So a switch can repeat the end of a local
day (flying west) or cut part of one off (flying east); the scheduler's due-check
(``scheduler.due``) is what keeps each job to exactly one run per local day across it.

``Clock`` is pure. ``current_clock()`` is the process's cached one, rebuilt from the
database by ``refresh_clock`` on startup, on every scheduler tick and after a trip edit,
so sync callers (Jinja filters, email views) can read it without a session.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mycoach.config import get_settings

__all__ = [
    "Clock",
    "Segment",
    "Switch",
    "TripZone",
    "current_clock",
    "is_valid_zone",
    "refresh_clock",
    "set_clock",
    "shift_hours",
    "zone_choices",
    "zones_conflict",
]

_UTC = ZoneInfo("UTC")


def is_valid_zone(name: str) -> bool:
    """Whether ``name`` is an IANA zone ``ZoneInfo`` knows (not a bare offset like "+9")."""
    if name not in available_timezones():
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


_PICKER_EXCLUDED = (
    "Etc/",
    "SystemV/",
    "posix/",
    "right/",
    "US/",
    "Canada/",
    "Brazil/",
    "Mexico/",
    "Chile/",
)


@lru_cache(maxsize=4)
def zone_choices(on: date) -> tuple[tuple[str, str], ...]:
    """The zone picker's options on ``on``: (IANA name, "Tokyo — Asia (UTC+9)"), by label.

    Region/City zones only; the legacy aliases (``US/Eastern``, ``Etc/GMT+5``) would
    list every place twice.
    """
    choices = []
    for name in available_timezones():
        if "/" not in name or name.startswith(_PICKER_EXCLUDED):
            continue
        region, _, place = name.partition("/")
        offset = _offset_hours(ZoneInfo(name), on)
        sign = "+" if offset >= 0 else "-"
        hours, minutes = divmod(round(abs(offset) * 60), 60)
        utc = f"UTC{sign}{hours}" + (f":{minutes:02d}" if minutes else "")
        city = place.split("/")[-1].replace("_", " ")
        choices.append((name, f"{city} — {region.replace('_', ' ')} ({utc})"))
    return tuple(sorted(choices, key=lambda c: c[1]))


def _noon(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time(12), tzinfo=zone)


def _offset_hours(zone: ZoneInfo, day: date) -> float:
    offset = _noon(day, zone).utcoffset()
    return 0.0 if offset is None else offset.total_seconds() / 3600


def shift_hours(zone: str, home: str, day: date) -> float:
    """``zone``'s clock minus ``home``'s on ``day``, in hours (DST-correct per day)."""
    return _offset_hours(ZoneInfo(zone), day) - _offset_hours(ZoneInfo(home), day)


@dataclass(frozen=True)
class TripZone:
    """The part of a Travel episode the clock reads: its days and its zone."""

    started_on: date
    ended_on: date | None
    zone: str

    def covers(self, day: date) -> bool:
        return self.started_on <= day and (self.ended_on is None or day <= self.ended_on)


def zones_conflict(a: TripZone, b: TripZone) -> bool:
    """Do two trips share a day on which their zones resolve to different offsets?

    Trips that only touch (one ends the day before the other starts) never conflict;
    nor do overlapping trips whose zones agree (Paris and Berlin).
    """
    first = max(a.started_on, b.started_on)
    ends = [d for d in (a.ended_on, b.ended_on) if d is not None]
    # Two open trips overlap for good; a year of days is more than enough to compare.
    last = min(ends) if ends else first + timedelta(days=366)
    if last < first:
        return False
    za, zb = ZoneInfo(a.zone), ZoneInfo(b.zone)
    day = first
    while day <= last:
        if _offset_hours(za, day) != _offset_hours(zb, day):
            return True
        day += timedelta(days=1)
    return False


def _midnight(day: date, zone: ZoneInfo) -> datetime:
    """The instant (aware UTC) that ``day`` starts on ``zone``'s clock."""
    return datetime.combine(day, time.min, tzinfo=zone).astimezone(_UTC)


@dataclass(frozen=True)
class Segment:
    """A stretch of time on one clock; ``start``/``end`` are aware UTC, None is unbounded."""

    start: datetime | None
    end: datetime | None
    zone: ZoneInfo

    def contains(self, instant: datetime) -> bool:
        return (self.start is None or self.start <= instant) and (
            self.end is None or instant < self.end
        )


@dataclass(frozen=True)
class Switch:
    """The instant the clock changes zone, and the wall time either side of it."""

    at: datetime
    before: ZoneInfo
    after: ZoneInfo

    @property
    def wall_before(self) -> datetime:
        """The local wall time the old clock had reached (naive)."""
        return self.at.astimezone(self.before).replace(tzinfo=None)

    @property
    def wall_after(self) -> datetime:
        """The local wall time the new clock starts from (naive)."""
        return self.at.astimezone(self.after).replace(tzinfo=None)


class Clock:
    """Which zone the athlete's clock is on at any instant."""

    def __init__(
        self,
        home: str,
        trips: Iterable[TripZone] = (),
        now: Callable[[], datetime] | None = None,
    ) -> None:
        """``now`` gives the current instant (aware); tests pin it, the app never does."""
        self.home = ZoneInfo(home)
        self._now = now or (lambda: datetime.now(UTC))
        self.trips = tuple(sorted(trips, key=lambda t: t.started_on))
        self.segments: tuple[Segment, ...] = self._build_segments()

    def _leave_at(self, trip: TripZone) -> datetime | None:
        """Midnight after ``ended_on`` on the clock being entered: the next trip's, or home's."""
        if trip.ended_on is None:
            return None
        next_day = trip.ended_on + timedelta(days=1)
        following = next(
            (t for t in self.trips if t is not trip and t.started_on == next_day), None
        )
        return _midnight(next_day, ZoneInfo(following.zone if following else self.home.key))

    def _build_segments(self) -> tuple[Segment, ...]:
        spans: list[tuple[datetime, datetime | None, ZoneInfo]] = []
        for trip in self.trips:
            zone = ZoneInfo(trip.zone)
            start, end = _midnight(trip.started_on, zone), self._leave_at(trip)
            if end is None or start < end:
                spans.append((start, end, zone))
        bounds = sorted({b for s, e, _ in spans for b in (s, e) if b is not None})
        edges: list[datetime | None] = [None, *bounds, None]
        segments: list[Segment] = []
        for lo, hi in zip(edges, edges[1:], strict=False):
            probe = lo if lo is not None else (hi - timedelta(seconds=1) if hi else None)
            zone = self.home
            if probe is not None:
                # The latest-entered trip active here wins (overlaps agree on offset).
                active = [z for s, e, z in spans if s <= probe and (e is None or probe < e)]
                if active:
                    zone = active[-1]
            if segments and segments[-1].zone.key == zone.key:
                segments[-1] = Segment(segments[-1].start, hi, zone)
            else:
                segments.append(Segment(lo, hi, zone))
        return tuple(segments)

    @property
    def switches(self) -> Sequence[Switch]:
        return [
            Switch(at=b.start, before=a.zone, after=b.zone)
            for a, b in zip(self.segments, self.segments[1:], strict=False)
            if b.start is not None
        ]

    def _aware(self, instant: datetime | None) -> datetime:
        """``instant`` as aware UTC: naive is UTC, None is now."""
        if instant is None:
            return self._now()
        return instant.replace(tzinfo=UTC) if instant.tzinfo is None else instant

    def zone_at(self, instant: datetime | None = None) -> ZoneInfo:
        instant = self._aware(instant)
        for segment in self.segments:
            if segment.contains(instant):
                return segment.zone
        return self.home  # unreachable: the segments cover all time

    def is_home(self, instant: datetime | None = None) -> bool:
        return self.zone_at(instant).key == self.home.key

    def local(self, instant: datetime | None = None) -> datetime:
        """``instant`` (naive is UTC; None is now) on the athlete's clock, aware."""
        instant = self._aware(instant)
        return instant.astimezone(self.zone_at(instant))

    def today(self, now: datetime | None = None) -> date:
        return self.local(now).date()

    def to_utc(self, wall: datetime) -> datetime:
        """Naive local wall time (what a ``datetime-local`` input sends) to naive UTC,
        read on the clock in effect now."""
        return wall.replace(tzinfo=self.zone_at()).astimezone(UTC).replace(tzinfo=None)

    def zone_tag(self, instant: datetime | None = None) -> str:
        """ " JST" when ``instant`` isn't on home time, else "": appended to shown times."""
        local = self.local(instant)
        if self.is_home(instant):
            return ""
        return f" {local.tzname()}"


_current: Clock | None = None


def current_clock() -> Clock:
    """The process's clock: home only until ``refresh_clock`` has read the trips."""
    global _current
    home = get_settings().timezone
    if _current is None or _current.home.key != home:
        _current = Clock(home)
    return _current


def set_clock(clock: Clock | None) -> None:
    """Replace the cached clock (None resets it to home only); for refreshes and tests."""
    global _current
    _current = clock


async def load_clock(session: AsyncSession, user_id: int = 1) -> Clock:
    """Build the clock from the user's Travel episodes that carry a zone."""
    from mycoach.models.life_context import EpisodeKind, LifeContextEpisode

    rows = (
        await session.execute(
            select(LifeContextEpisode).where(
                LifeContextEpisode.user_id == user_id,
                LifeContextEpisode.kind == EpisodeKind.TRAVEL,
                LifeContextEpisode.timezone.is_not(None),
            )
        )
    ).scalars()
    trips = [TripZone(r.started_on, r.ended_on, r.timezone) for r in rows if r.timezone]
    return Clock(get_settings().timezone, trips)


async def refresh_clock(session: AsyncSession, user_id: int = 1) -> Clock:
    clock = await load_clock(session, user_id)
    set_clock(clock)
    return clock
