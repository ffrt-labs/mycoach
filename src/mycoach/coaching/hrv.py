"""HRV as both the prompt and the email write it (#197): one formatting, two renderings.

Garmin's personal baseline band (``hrv_baseline_low``/``hrv_baseline_high``) is the
reference the 7-day average is read against; before Garmin has one there is no band.

``low_hrv_streak`` is the flag Coaching principles v2 read for cyclic sighing and the
recovery block (#296). Evidence: docs/research/daily-blueprint.md section 2.3 and
docs/research/health-metrics.md section 3, rule 5.
"""

from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from typing import Any

LOW_HRV_STREAK_DAYS = 3
"""Nights running with HRV below Garmin's Low threshold (``lowUpper``) that make a
low-HRV streak. A convention (health-metrics.md section 3, rule 5)."""


def format_ms(value: Any) -> str:
    """A millisecond value without a spurious ``.0`` (52.0 -> "52", 61.5 -> "61.5")."""
    return f"{float(value):g}"


def hrv_status_word(status: Any) -> str:
    """Garmin's status code as a word: BALANCED -> Balanced, LOW_STRESS -> Low stress."""
    return str(status).replace("_", " ").capitalize()


def hrv_band(snapshot: dict[str, Any]) -> tuple[Any, Any] | None:
    """``(low, high)`` of Garmin's baseline band for the day, or None while it is building."""
    low, high = snapshot.get("hrv_baseline_low"), snapshot.get("hrv_baseline_high")
    if low is None or high is None:
        return None
    return low, high


def hrv_band_text(snapshot: dict[str, Any]) -> str | None:
    """``"47–58"``, or None without a band."""
    found = hrv_band(snapshot)
    return None if found is None else f"{format_ms(found[0])}–{format_ms(found[1])}"


def hrv_below_band(snapshot: Mapping[str, Any]) -> bool | None:
    """Whether the 7-day average is under Garmin's baseline band (``hrv_baseline_low``).

    None without an average or a band: no signal, nothing inferred.
    """
    avg, low = snapshot.get("hrv_7day_avg"), snapshot.get("hrv_baseline_low")
    if avg is None or low is None:
        return None
    return bool(avg < low)


def below_low(snapshot: Mapping[str, Any] | None) -> bool | None:
    """Whether last night's HRV is under that day's ``lowUpper``; None without both."""
    if snapshot is None:
        return None
    hrv, low_upper = snapshot.get("hrv_last_night_ms"), snapshot.get("hrv_baseline_low_upper")
    if hrv is None or low_upper is None:
        return None
    return bool(hrv < low_upper)


def low_hrv_streak(snapshots: Iterable[Mapping[str, Any]], today: date) -> bool | None:
    """Whether each of the ``LOW_HRV_STREAK_DAYS`` nights ending ``today`` had HRV below
    that day's ``lowUpper``.

    Each night's own reading (``hrv_last_night_ms``) is read, not the 7-day average:
    the average below ``lowUpper`` is already Garmin's Low status. ``snapshots`` carry
    ``snapshot_date`` (``YYYY-MM-DD``), in any order. One night at or above its
    threshold settles it (False); otherwise a missing night or threshold is None: no
    flag, nothing inferred.
    """
    by_day = {str(s.get("snapshot_date")): s for s in snapshots}
    nights = [
        below_low(by_day.get(str(today - timedelta(days=i)))) for i in range(LOW_HRV_STREAK_DAYS)
    ]
    if False in nights:
        return False
    if None in nights:
        return None
    return True
