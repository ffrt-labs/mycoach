"""Minutes per heart-rate zone, decoded from the stored ``hr_zones`` JSON (#224).

The stored text is the source's own shape: Garmin's ``{"zoneNumber", "secsInZone"}``
list, or the older ``{"zone", "minutes"}`` list. Decoding it is health's job; the
Health-data API hands out only the result, as ``zone_minutes``.
"""

import json


def decode_zone_minutes(hr_zones: str | None) -> dict[int, float]:
    """Zone number (1..5) to minutes. Empty when the data is missing or unusable.

    Entries with a zone outside 1..5 or non-numeric minutes are dropped; a zone that
    appears twice is summed.
    """
    if not hr_zones:
        return {}
    try:
        zones = json.loads(hr_zones)
    except (json.JSONDecodeError, TypeError):
        return {}
    if not isinstance(zones, list):
        return {}
    out: dict[int, float] = {}
    for z in zones:
        if not isinstance(z, dict):
            continue
        number = z.get("zoneNumber") or z.get("zone")
        minutes = z.get("minutes")
        if minutes is None and isinstance(z.get("secsInZone"), (int, float)):
            minutes = z["secsInZone"] / 60
        if isinstance(number, int) and 1 <= number <= 5 and isinstance(minutes, (int, float)):
            out[number] = out.get(number, 0.0) + float(minutes)
    return out
