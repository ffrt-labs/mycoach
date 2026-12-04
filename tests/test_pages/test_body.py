"""The Body page and its dashboard shortcut (ticket #198)."""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from httpx import AsyncClient

from mycoach import health

pytestmark = pytest.mark.anyio

PROTOCOL = (
    "Morning, after the bathroom, before food. Waist at the navel, end of a normal exhale, "
    "average 2 readings."
)


async def test_the_page_has_the_form_the_protocol_hint_and_height(client: AsyncClient) -> None:
    resp = await client.get("/body")

    assert resp.status_code == 200
    for field in ('name="measured_at"', 'name="weight_kg"', 'name="waist_cm"', 'name="note"',
                  'name="height_cm"'):  # fmt: skip
        assert field in resp.text
    assert PROTOCOL in resp.text
    assert "No measurements yet" in resp.text


async def test_the_page_lists_entries_in_local_time_with_delete(client: AsyncClient) -> None:
    # 07:00 UTC in July is 08:00 in London.
    recorded = await health.record_body_measurement(
        1, measured_at=datetime(2026, 7, 10, 7, 0), weight_kg=82.4, note="post-holiday"
    )
    await health.set_athlete_height(1, 181.5)

    resp = await client.get("/body")

    assert "82.4" in resp.text
    assert "post-holiday" in resp.text
    assert "10 Jul 2026, 08:00" in resp.text
    assert f"deleteMeasurement({recorded.id})" in resp.text
    assert 'value="181.5"' in resp.text


async def test_only_unpushed_weights_carry_the_not_yet_in_garmin_badge(
    client: AsyncClient, fake_garmin: MagicMock
) -> None:
    pushed = await health.record_body_measurement(
        1, measured_at=datetime(2026, 7, 8, 7, 0), weight_kg=82.9
    )
    await health.push_weight_to_garmin(1, pushed.id)
    await health.record_body_measurement(1, measured_at=datetime(2026, 7, 9, 7, 0), waist_cm=91.0)
    await health.record_body_measurement(1, measured_at=datetime(2026, 7, 10, 7, 0), weight_kg=82.4)

    resp = await client.get("/body")

    assert resp.text.count("not yet in Garmin") == 1


async def test_body_is_in_the_nav(client: AsyncClient) -> None:
    resp = await client.get("/body")

    assert 'href="/body"' in resp.text


async def test_the_dashboard_has_a_log_weight_waist_shortcut(client: AsyncClient) -> None:
    resp = await client.get("/")

    assert 'href="/body"' in resp.text
    assert "Log weight/waist" in resp.text


async def test_with_no_strength_tests_the_section_invites_a_first_reading(
    client: AsyncClient,
) -> None:
    resp = await client.get("/body")

    assert "Strength tests" in resp.text
    for field in ('name="grip_left_kg"', 'name="grip_right_kg"', 'name="dead_hang_s"',
                  'name="carry_load_kg"', 'name="carry_duration_s"'):  # fmt: skip
        assert field in resp.text
    assert "No strength tests yet" in resp.text
    assert resp.text.count("data-strength-due") == 3


async def test_strength_tests_show_the_latest_its_change_and_the_history(
    client: AsyncClient,
) -> None:
    now = datetime.utcnow()
    await health.record_strength_test(1, measured_at=now - timedelta(days=40), dead_hang_s=60.0)
    latest = await health.record_strength_test(
        1, measured_at=now - timedelta(days=2), dead_hang_s=65.0, note="fresh"
    )

    resp = await client.get("/body")

    assert "65 s" in resp.text
    assert "+5 s" in resp.text
    assert "(2 days ago)" in resp.text
    assert "fresh" in resp.text
    assert f"deleteStrengthTest({latest.id})" in resp.text
    assert resp.text.count("data-strength-due") == 2  # grip and carry: never recorded


async def test_the_carry_shows_its_load_and_duration_changes(client: AsyncClient) -> None:
    now = datetime.utcnow()
    await health.record_strength_test(
        1, measured_at=now - timedelta(days=30), carry_load_kg=64.0, carry_duration_s=30.0
    )
    await health.record_strength_test(
        1, measured_at=now - timedelta(days=1), carry_load_kg=64.0, carry_duration_s=90.0
    )

    resp = await client.get("/body")

    assert "64 kg · 90 s" in resp.text
    assert "(+0 kg, +60 s)" in resp.text
