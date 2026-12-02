"""The code-rendered Resting HR line in the briefing emails (#201)."""

import re
from unittest.mock import MagicMock, patch

import pytest

from mycoach.coaching.resting_hr import RestingHrSummary
from mycoach.config import Settings
from mycoach.email.sender import send_briefing_unavailable, send_daily_briefing


def _settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        email_enabled=True,
        email_from="coach@example.com",
        email_to="user@example.com",
        email_resend_api_key="re_test_key",
        env="test",
    )


def _summary(
    avg_7d: int | None = 54,
    prev_avg_7d: int | None = 52,
    change: int | None = 2,
    trend: str | None = "up",
    today: int | None = 58,
    elevated: bool = False,
) -> RestingHrSummary:
    return RestingHrSummary(
        avg_7d=avg_7d,
        prev_avg_7d=prev_avg_7d,
        change=change,
        trend=trend,  # type: ignore[arg-type]
        today=today,
        elevated=elevated,
    )


@patch("mycoach.email.sender.send_email", return_value=True)
def _briefing_html(resting_hr: RestingHrSummary | None, mock_send: MagicMock) -> str:
    send_daily_briefing(None, resting_hr=resting_hr, settings=_settings())
    return str(mock_send.call_args[0][2])


@patch("mycoach.email.sender.send_email", return_value=True)
def _unavailable_html(resting_hr: RestingHrSummary | None, mock_send: MagicMock) -> str:
    send_briefing_unavailable(
        day="2026-12-01",
        failures=3,
        is_broken=True,
        can_still_retry=False,
        resting_hr=resting_hr,
        settings=_settings(),
    )
    return str(mock_send.call_args[0][2])


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _line(html: str) -> str:
    """The Resting HR line's text, tags stripped."""
    match = re.search(r'<div class="p rhr-line"[^>]*>(.*?)</div>', html, re.S)
    assert match, "no Resting HR line"
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", match.group(1))).strip()


def _tone_of(html: str, text: str) -> str | None:
    """The tone class of the span holding ``text`` in the line, or None."""
    match = re.search(rf'<span class="tone-(\w+)">{re.escape(text)}</span>', html)
    return match.group(1) if match else None


def test_briefing_line_shows_the_average_the_signed_change_and_today() -> None:
    html = _briefing_html(_summary())

    assert _line(html) == "Resting HR 54 bpm 7-day avg · +2 vs previous 7 days · today 58 bpm"
    assert "Last night" in _text(html)


@pytest.mark.parametrize(
    ("change", "trend", "shown", "tone"),
    [(2, "up", "+2", "watch"), (-3, "down", "−3", "good"), (1, "neutral", "+1", None)],
)
def test_trend_tone_lower_is_better(change: int, trend: str, shown: str, tone: str | None) -> None:
    html = _briefing_html(_summary(change=change, trend=trend))

    assert f"{shown} vs previous 7 days" in _line(html)
    assert _tone_of(html, f"{shown} vs previous 7 days") == tone


def test_elevated_today_is_flagged_in_the_alert_tone() -> None:
    html = _briefing_html(_summary(today=60, elevated=True))

    assert _line(html).endswith("today 60 bpm, +6 above avg")
    assert _tone_of(html, "today 60 bpm, +6 above avg") == "alert"


def test_without_a_trend_the_average_still_shows() -> None:
    html = _briefing_html(_summary(prev_avg_7d=None, change=None, trend=None, today=None))

    assert _line(html) == "Resting HR 54 bpm 7-day avg"


def test_no_average_no_line() -> None:
    assert "rhr-line" not in _briefing_html(_summary(avg_7d=None, change=None, trend=None))
    assert "rhr-line" not in _briefing_html(None)


def test_unavailable_email_renders_the_same_line() -> None:
    html = _unavailable_html(_summary(today=60, elevated=True))

    assert _line(html) == (
        "Resting HR 54 bpm 7-day avg · +2 vs previous 7 days · today 60 bpm, +6 above avg"
    )
    assert "rhr-line" not in _unavailable_html(None)
