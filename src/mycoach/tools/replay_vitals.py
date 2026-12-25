"""Replay the Vitals check over saved Garmin history, to judge its thresholds (#317).

    python -m mycoach.tools.replay_vitals [--since YYYY-MM-DD]
        [--breathing-key PATH] [--skin-temp-key PATH]

Run it where the app's environment is loaded, e.g. ``docker compose exec mycoach ...``. It
only reads: every transaction it opens is read-only, so the database refuses a write. It
prints dates, readings, payload key names and flags; no activity titles and no notes.

First it reports which overnight readings the stored payloads hold, then which mornings
would have asked "Feeling ill?", with the baseline ending the night before and again with
the most recent ``GAP_NIGHTS`` nights left out. The rules are ``coaching/vitals.py``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Any

from sqlalchemy import event, select
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from mycoach import health
from mycoach.coaching.athlete import athlete_id_for
from mycoach.coaching.life_context import Episode, episodes_between, ramp_back_on
from mycoach.coaching.vitals import (
    Night,
    Vital,
    VitalsAssessment,
    assess,
    is_hard_session,
    mornings_asked,
)
from mycoach.health.runtime import health_session
from mycoach.models.health import DailyHealthSnapshot
from mycoach.models.life_context import EpisodeKind

GAP_NIGHTS = 7
"""The nights Miller 2020 leaves between a night and its baseline."""
EARLY_DAYS = 2
"""A morning this close before an illness counts as an early catch, not a false alarm."""
SKIN_TEMP_MIN_RISES = (0.0, 0.3, 0.5, 1.0)
"""Candidate minimum rises to choose from, in the payload's own unit."""
DAYS_PER_MONTH = 30.44

BREATHING_KEYS = (
    "respiration.avgSleepRespirationValue",
    "sleep.dailySleepDTO.averageRespirationValue",
)
SKIN_TEMP_KEYS = (
    "sleep.avgSkinTempDeviationC",
    "sleep.dailySleepDTO.avgSkinTempDeviationC",
)
"""Where the readings are expected; ``--*-key`` overrides them once the real key names have
been printed. One key serves the whole history, so readings never mix sources."""
_KEY_WORDS = ("respiration", "skintemp")


@dataclass(frozen=True)
class SavedDay:
    night: Night
    keys: frozenset[str]
    """Paths of the breathing and skin temperature values its payload holds."""


@dataclass(frozen=True)
class History:
    days: list[SavedDay]
    episodes: list[Episode]
    hard_days: frozenset[date]
    breathing_key: str | None
    skin_temp_key: str | None


def make_read_only(engine: AsyncEngine) -> None:
    """Have the database itself refuse writes in every transaction on ``engine``."""

    def _begin(conn: Connection) -> None:
        sqlite = conn.dialect.name == "sqlite"
        conn.exec_driver_sql("PRAGMA query_only = ON" if sqlite else "SET TRANSACTION READ ONLY")

    event.listen(engine.sync_engine, "begin", _begin)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _at(payload: Any, path: str | None) -> float | None:
    """The number at a dotted path, None when there isn't one."""
    if path is None:
        return None
    for part in path.split("."):
        payload = payload.get(part) if isinstance(payload, Mapping) else None
    return _number(payload)


def _paths(payload: Any, prefix: str = "") -> Iterator[str]:
    if not isinstance(payload, Mapping):
        return
    for key, value in payload.items():
        path = f"{prefix}{key}"
        if _number(value) is not None and any(w in str(key).lower() for w in _KEY_WORDS):
            yield path
        yield from _paths(value, f"{path}.")


def _payload(raw: str | None) -> Any:
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def _breathing(payload: Any, path: str | None) -> float | None:
    """A breathing rate; zero or a negative number is a placeholder, not a reading."""
    value = _at(payload, path)
    return value if value is not None and value > 0 else None


def _best_key(candidates: Sequence[str], payloads: Sequence[Any], *, positive: bool) -> str | None:
    """The candidate with the most readings, None when none has any."""
    read = _breathing if positive else _at
    counts = {k: sum(read(p, k) is not None for p in payloads) for k in candidates}
    best = max(candidates, key=lambda k: counts[k])
    return best if counts[best] else None


async def load_history(
    session: AsyncSession,
    user_id: int,
    *,
    today: date,
    breathing_key: str | None = None,
    skin_temp_key: str | None = None,
) -> History:
    athlete_id = await athlete_id_for(session, user_id)
    s = DailyHealthSnapshot
    async with health_session() as hs:
        rows = (
            await hs.execute(
                select(
                    s.snapshot_date,
                    s.resting_hr,
                    s.hrv_last_night_ms,
                    s.hrv_baseline_low_upper,
                    s.raw_data,
                )
                .where(s.user_id == athlete_id, s.data_source == "garmin", s.snapshot_date <= today)
                .order_by(s.snapshot_date)
            )
        ).all()
    parsed = [(row, _payload(row.raw_data)) for row in rows]
    payloads = [p for _, p in parsed]
    breathing_key = breathing_key or _best_key(BREATHING_KEYS, payloads, positive=True)
    skin_temp_key = skin_temp_key or _best_key(SKIN_TEMP_KEYS, payloads, positive=False)
    days = [
        SavedDay(
            night=Night(
                day=row.snapshot_date,
                resting_hr=row.resting_hr,
                hrv_ms=row.hrv_last_night_ms,
                hrv_low_upper=row.hrv_baseline_low_upper,
                breathing=_breathing(payload, breathing_key),
                skin_temp=_at(payload, skin_temp_key),
            ),
            keys=frozenset(_paths(payload)),
        )
        for row, payload in parsed
    ]
    hard: set[date] = set()
    episodes: list[Episode] = []
    if days:
        first = days[0].night.day
        episodes = await episodes_between(session, user_id, first, today)
        week = first - timedelta(days=first.weekday() + 7)
        while week <= today:
            facts = await health.get_activity_facts(athlete_id, week)
            hard |= {a["start_date"] for a in facts if is_hard_session(a)}
            week += timedelta(days=7)
    return History(days, episodes, frozenset(hard), breathing_key, skin_temp_key)


def _illnesses(history: History) -> list[Episode]:
    return [e for e in history.episodes if e.kind == EpisodeKind.ILLNESS]


def _context(history: History, day: date) -> str:
    notes = [
        f"{e.kind.value} day {(day - e.started_on).days + 1}"
        for e in history.episodes
        if e.covers(day, day)
    ]
    if (ramp := ramp_back_on(history.episodes, day)) is not None:
        notes.append(f"ramp-back day {ramp.day}/{ramp.length}")
    notes += [
        f"{(e.started_on - day).days} day(s) before an illness"
        for e in _illnesses(history)
        if 0 < (e.started_on - day).days <= EARLY_DAYS
    ]
    if day - timedelta(days=1) in history.hard_days:
        notes.append("hard session the day before")
    return ", ".join(notes) or "nothing on record"


def _readings(night: Night, a: VitalsAssessment) -> str:
    def one(v: Vital) -> str:
        if v is Vital.RESTING_HR:
            return f"resting HR {night.resting_hr} (7-day avg {a.resting_hr_avg})"
        if v is Vital.HRV:
            return f"HRV {night.hrv_ms:g} (low threshold {night.hrv_low_upper:g})"
        value = night.breathing if v is Vital.BREATHING else night.skin_temp
        b = a.baselines[v]
        name = "breathing" if v is Vital.BREATHING else "skin temp"
        return f"{name} {value:.1f} (baseline {b.mean:.1f}, SD {b.sd:.2f})"

    return "; ".join(one(v) for v in a.vitals_off)


def _data_check(history: History) -> list[str]:
    nights = [d.night for d in history.days]
    total = len(nights)
    counts = (
        ("resting HR", sum(n.resting_hr is not None for n in nights)),
        ("HRV last night", sum(n.hrv_ms is not None for n in nights)),
        ("HRV low threshold", sum(n.hrv_low_upper is not None for n in nights)),
        ("sleeping breathing rate", sum(n.breathing is not None for n in nights)),
        ("skin temperature", sum(n.skin_temp is not None for n in nights)),
    )
    lines = ["== 1. Data ==", f"{total} days, {nights[0].day} to {nights[-1].day}"]
    lines += [f"  {name}: {n}/{total}" for name, n in counts]
    lines.append(f"  breathing read from: {history.breathing_key or 'not found'}")
    lines.append(f"  skin temperature read from: {history.skin_temp_key or 'not found'}")
    lines.append("Breathing and skin temperature keys in the payloads (days with a number):")
    keys = Counter(k for d in history.days for k in d.keys)
    lines += [f"  {n:>4}  {key}" for key, n in sorted(keys.items())] or ["  none"]
    return lines


def _replay(history: History, since: date, gap: int, title: str) -> list[str]:
    nights = {d.night.day: d.night for d in history.days}
    found = [a for a in assess(nights.values(), gap_nights=gap) if a.day >= since]
    ill = _illnesses(history)
    silenced = frozenset(
        a.day
        for a in found
        if any(e.covers(a.day, a.day) for e in ill)
        or ramp_back_on(history.episodes, a.day) is not None
    )
    early = {e.started_on - timedelta(days=i) for e in ill for i in range(1, EARLY_DAYS + 1)}
    asked = mornings_asked(found, silenced)
    signals = [a for a in found if a.has_signal]

    lines = [f"== {title} =="]
    lines.append(f"{sum(a.could_signal for a in found)}/{len(found)} nights had enough to judge")
    lines.append(
        "Nights each vital was off: "
        + ", ".join(
            f"{v.value} {sum(a.off[v] is True for a in found)}"
            f"/{sum(a.off[v] is not None for a in found)}"
            for v in Vital
        )
    )
    lines.append("Nights with enough vitals off:")
    for a in signals:
        state = "ASK" if a.day in asked else "quiet"
        lines.append(f"  {a.day}  {state:<5}  {_readings(nights[a.day], a)}")
        lines.append(f"{'':21}{_context(history, a.day)}")
    if not signals:
        lines.append("  none")

    well = [a for a in found if a.could_signal and a.day not in silenced | early]
    months = len(well) / DAYS_PER_MONTH
    if months:
        every = sum(a.has_signal for a in well)
        limited = sum(a.day in asked for a in well)
        lines.append(
            f"Questions a month outside illness, ramp-back and the {EARLY_DAYS} days before an "
            f"illness ({months:.1f} months): {limited / months:.1f} ({limited} in all); "
            f"without the two-morning limit {every / months:.1f} ({every})"
        )
    else:
        lines.append("Questions a month: not enough nights to say")

    lines.append("Logged illnesses, and the first night with enough vitals off:")
    listed = [e for e in ill if e.last_day(found[-1].day) >= since] if found else []
    for e in listed:
        window = [
            a
            for a in found
            if a.day >= e.started_on - timedelta(days=EARLY_DAYS)
            and a.day <= e.last_day(found[-1].day)
        ]
        first = next((a.day for a in window if a.has_signal), None)
        if first is not None:
            offset = (first - e.started_on).days
            when = f"{first} ({-offset} day(s) before)" if offset < 0 else f"day {offset + 1}"
        elif any(a.could_signal for a in window):
            when = "never"
        else:
            when = "not enough readings to say"
        end = e.ended_on or "still open"
        lines.append(f"  {e.started_on} to {end} ({e.severity or 'no severity'}): {when}")
    if not listed:
        lines.append("  none, so how many illnesses it would catch is unknown")
    return lines


def _skin_temp(history: History, since: date) -> list[str]:
    nights = [d.night for d in history.days]
    found = [a for a in assess(nights) if a.day >= since]
    sds = [b.sd for a in found if (b := a.baselines.get(Vital.SKIN_TEMP)) is not None]
    if not sds:
        return []
    lines = [
        "== 4. Skin temperature minimum rise ==",
        f"Median baseline SD {median(sds):.2f} over {len(sds)} nights. Nights off at each minimum:",
    ]
    for rise in SKIN_TEMP_MIN_RISES:
        off = [
            a
            for a in assess(nights, skin_temp_min_rise=rise)
            if a.day >= since and a.off[Vital.SKIN_TEMP]
        ]
        signals = sum(a.has_signal for a in off)
        lines.append(f"  {rise:.1f}: {len(off)} off, {signals} of them with enough vitals off")
    return lines


def report(history: History, since: date | None = None) -> str:
    if not history.days:
        return "No Garmin health snapshots found."
    start = since or history.days[0].night.day
    lines = [
        *_data_check(history),
        "",
        *_replay(history, start, 0, "2. Replay: baseline ends the night before"),
        "",
        *_replay(
            history, start, GAP_NIGHTS, f"3. Replay: baseline leaves out the last {GAP_NIGHTS}"
        ),
        "",
        *_skin_temp(history, start),
    ]
    return "\n".join(lines).rstrip()


async def _run(args: argparse.Namespace) -> str:
    from mycoach import database
    from mycoach.clock import current_clock

    engines = {id(e): e for e in (database.engine, database.health_engine)}
    for engine in engines.values():
        make_read_only(engine)
    async with database.async_session() as session:
        history = await load_history(
            session,
            args.user,
            today=current_clock().today(),
            breathing_key=args.breathing_key,
            skin_temp_key=args.skin_temp_key,
        )
    return report(history, args.since)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--user", type=int, default=1, help="MyCoach user id (default 1).")
    parser.add_argument(
        "--since",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="Judge nights from this day. Earlier ones still feed the baselines.",
    )
    parser.add_argument("--breathing-key", metavar="PATH", help="Dotted path in raw_data.")
    parser.add_argument("--skin-temp-key", metavar="PATH", help="Dotted path in raw_data.")
    print(asyncio.run(_run(parser.parse_args(argv))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
