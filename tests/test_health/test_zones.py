"""Health decodes the stored ``hr_zones`` JSON into minutes per zone (#224)."""

import json

import pytest

from mycoach.health.zones import decode_zone_minutes


def test_garmins_zone_number_and_seconds_form() -> None:
    stored = json.dumps(
        [
            {"zoneNumber": 1, "secsInZone": 336},
            {"zoneNumber": 2, "secsInZone": 1038},
            {"zoneNumber": 3, "secsInZone": 0},
        ]
    )
    assert decode_zone_minutes(stored) == {1: 5.6, 2: 17.3, 3: 0.0}


def test_the_older_zone_and_minutes_form() -> None:
    stored = json.dumps([{"zone": 1, "minutes": 10}, {"zone": 2, "minutes": 20.5}])
    assert decode_zone_minutes(stored) == {1: 10.0, 2: 20.5}


@pytest.mark.parametrize("stored", [None, "", "{not json", '{"zone": 1}', '"z1"', "[]"])
def test_unusable_data_gives_no_zones(stored: str | None) -> None:
    assert decode_zone_minutes(stored) == {}


def test_zone_numbers_outside_one_to_five_and_non_numeric_minutes_are_dropped() -> None:
    stored = json.dumps(
        [
            {"zoneNumber": 0, "secsInZone": 60},
            {"zoneNumber": 6, "secsInZone": 60},
            {"zone": 2, "minutes": "ten"},
            {"zoneNumber": 3, "secsInZone": 120},
            "not a zone",
        ]
    )
    assert decode_zone_minutes(stored) == {3: 2.0}


def test_duplicate_zones_are_summed() -> None:
    stored = json.dumps([{"zone": 2, "minutes": 10}, {"zoneNumber": 2, "secsInZone": 300}])
    assert decode_zone_minutes(stored) == {2: 15.0}
