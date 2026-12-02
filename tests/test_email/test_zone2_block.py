"""The code-rendered "Zone 2 this week" block of the daily briefing email (#203)."""

import html as html_lib
import json
import re
from datetime import date
from typing import Any
from unittest.mock import MagicMock, patch

from mycoach.coaching.zone2 import Zone2Summary, summarize_zone2
from mycoach.config import Settings
from mycoach.email.sender import send_daily_briefing

TODAY = date(2026, 12, 3)  # a Thursday


def _settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        email_enabled=True,
        email_from="coach@example.com",
        email_to="user@example.com",
        email_resend_api_key="re_test_key",
        env="test",
    )


def _activity(start: str, **minutes: float) -> dict[str, Any]:
    zones = [{"zoneNumber": int(z[1:]), "secsInZone": round(m * 60)} for z, m in minutes.items()]
    return {"start_time": start, "hr_zones": json.dumps(zones) if zones else None}


def _summary(
    this_week: list[dict[str, Any]], last_week: list[dict[str, Any]] | None = None
) -> Zone2Summary:
    return summarize_zone2(this_week=this_week, last_week=last_week or [], today=TODAY, target=180)


@patch("mycoach.email.sender.send_email", return_value=True)
def _briefing_html(summary: Zone2Summary | None, mock_send: MagicMock) -> str:
    send_daily_briefing(None, zone2=summary, settings=_settings())
    return str(mock_send.call_args[0][2])


def _block(html: str) -> str | None:
    match = re.search(r"<!-- Zone 2 -->(.*?)<!-- /Zone 2 -->", html, re.S)
    return match.group(1) if match else None


def _plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _week() -> Zone2Summary:
    return _summary(
        [
            _activity("2026-11-30 07:00:00", z1=5, z2=40, z3=3),
            _activity("2026-12-02 18:30:00", z2=55, z4=2, z5=1),
            _activity("2026-12-02 08:00:00"),
        ],
        [_activity("2026-11-25 07:00:00", z2=120)],
    )


def test_the_block_shows_this_weeks_zone2_against_the_target_and_last_week() -> None:
    block = _block(_briefing_html(_week()))

    assert block is not None
    text = _plain(block)
    assert "Zone 2 this week" in text
    assert "95 / 180 min" in text
    assert "85 min to go" in text
    assert "Last week: 120 min" in text


def test_the_bar_fills_to_this_weeks_share_of_the_target() -> None:
    block = _block(_briefing_html(_week()))

    assert block is not None
    assert re.search(r'class="zone-z2"[^>]*width:53%', block)
    assert re.search(r'class="bar-track"[^>]*width:47%', block)


def test_the_other_bands_are_shown_without_a_target() -> None:
    text = _plain(_block(_briefing_html(_week())) or "")

    assert "Z1 5 min" in text
    assert "Z3 3 min" in text
    assert "Z4–5 3 min" in text


def test_activities_without_zone_data_are_counted() -> None:
    text = _plain(_block(_briefing_html(_week())) or "")

    assert "1 activity had no HR zone data" in text


def test_no_missing_data_line_when_every_activity_had_zones() -> None:
    text = _plain(_block(_briefing_html(_summary([_activity("2026-12-01 07:00:00", z2=30)]))) or "")

    assert "no HR zone data" not in text


def test_a_met_target_fills_the_bar_and_says_so() -> None:
    block = _block(_briefing_html(_summary([_activity("2026-12-01 07:00:00", z2=200)])))

    assert block is not None
    assert "200 / 180 min" in _plain(block)
    assert "Target met" in _plain(block)
    assert 'class="bar-track"' not in block


def test_monday_with_only_last_weeks_data_still_shows_the_block() -> None:
    summary = summarize_zone2(
        this_week=[],
        last_week=[_activity("2026-11-26 07:00:00", z2=160)],
        today=date(2026, 11, 30),
        target=180,
    )

    block = _block(_briefing_html(summary))

    assert block is not None
    assert "0 / 180 min" in _plain(block)
    assert "Last week: 160 min" in _plain(block)
    assert 'class="zone-z2"' not in block


def test_the_block_is_hidden_without_zone_data_in_either_week() -> None:
    assert _block(_briefing_html(_summary([_activity("2026-12-01 07:00:00")]))) is None
    assert _block(_briefing_html(None)) is None


def test_every_inline_background_in_the_block_has_a_dark_mode_override() -> None:
    """#266: a light colour typed inline must come with a class that dark mode recolours."""
    html = _briefing_html(_week())
    block = _block(html) or ""
    dark = html[html.index("prefers-color-scheme: dark") :]

    cells = re.findall(r'class="([^"]*)"[^>]*style="[^"]*background:', block)
    assert cells
    for classes in cells:
        assert any(
            re.search(rf"\.{re.escape(c)} \{{[^}}]*background:[^}}]*!important", dark)
            for c in classes.split()
        ), classes
