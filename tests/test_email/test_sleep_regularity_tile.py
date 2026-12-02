"""The code-rendered wake-time regularity tile in the briefing's Last night block (#202)."""

import html as html_lib
import re
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pytest

from mycoach.coaching.sleep_regularity import (
    SleepRegularitySummary,
    summarize_sleep_regularity,
)
from mycoach.config import Settings
from mycoach.email.sender import send_daily_briefing

LAST_NIGHT = date(2026, 12, 1)


def _settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        email_enabled=True,
        email_from="coach@example.com",
        email_to="user@example.com",
        email_resend_api_key="re_test_key",
        env="test",
    )


def _summary(wakes: list[str | None]) -> SleepRegularitySummary:
    start = LAST_NIGHT - timedelta(days=6)
    return summarize_sleep_regularity(
        [
            {"date": str(start + timedelta(days=i)), "bed_time": None, "wake_time": w}
            for i, w in enumerate(wakes)
        ]
    )


@patch("mycoach.email.sender.send_email", return_value=True)
def _briefing_html(
    summary: SleepRegularitySummary | None, mock_send: MagicMock, hrv: dict | None = None
) -> str:
    send_daily_briefing(None, hrv=hrv, sleep_regularity=summary, settings=_settings())
    return str(mock_send.call_args[0][2])


def _tile(html: str) -> re.Match[str] | None:
    """The Wake time tile: its value and its sub line with the sub's classes."""
    return re.search(
        r'<div class="muted">Wake time</div>\s*<div[^>]*>(.*?)</div>\s*'
        r'<div class="([^"]*)"[^>]*>(.*?)</div>',
        html,
        re.S,
    )


def _plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


@pytest.mark.parametrize(
    ("early", "late", "value", "sub", "tone"),
    [
        ("06:30", "07:30", "±30min", "7 nights · Regular", "good"),
        ("06:15", "07:45", "±45min", "7 nights · Variable", "watch"),
        ("05:30", "08:30", "±90min", "7 nights · Irregular", "alert"),
    ],
)
def test_the_tile_shows_the_wake_time_sd_and_its_status_in_tone(
    early: str, late: str, value: str, sub: str, tone: str
) -> None:
    tile = _tile(_briefing_html(_summary([early, late] * 3 + [None])))

    assert tile, "no Wake time tile"
    assert _plain(tile.group(1)) == value
    assert _plain(tile.group(3)) == sub
    assert f"tone-{tone}" in tile.group(2).split()


def test_the_tile_sits_with_last_nights_sleep_tiles() -> None:
    html = _briefing_html(
        _summary(["06:30", "06:45", "07:00", "06:30", "06:45", "07:00", "06:45"]),
        hrv={"sleep_score": 82, "resting_hr": 50},
    )

    night = html.split(">Last night</", 1)[1]
    assert night.index(">Sleep score<") < night.index(">Resting HR<") < night.index(">Wake time<")


def test_without_enough_nights_there_is_no_tile() -> None:
    html = _briefing_html(_summary(["06:00", None, "09:00", None, "06:30", None, "10:00"]))

    assert _tile(html) is None
    assert "Wake time" not in html


def test_without_a_summary_there_is_no_tile() -> None:
    assert "Wake time" not in _briefing_html(None)
