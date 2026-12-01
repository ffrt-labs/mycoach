"""The code-rendered VO2max block in the briefing emails (#200)."""

import re
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from mycoach.coaching.prompt_builder import daily_briefing_variables
from mycoach.coaching.vo2max import Vo2maxSummary, summarize_vo2max
from mycoach.config import Settings
from mycoach.email.sender import send_briefing_unavailable, send_daily_briefing

YESTERDAY = date(2026, 11, 30)


def _settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        email_enabled=True,
        email_from="coach@example.com",
        email_to="user@example.com",
        email_resend_api_key="re_test_key",
        env="test",
    )


def _summary(*weekly: float | None) -> Vo2maxSummary:
    values = [v for w in weekly for v in [w] * 7]
    start = YESTERDAY - timedelta(days=len(values) - 1)
    return summarize_vo2max(
        [{"date": str(start + timedelta(days=i)), "vo2_max": v} for i, v in enumerate(values)]
    )


@patch("mycoach.email.sender.send_email", return_value=True)
def _briefing_html(vo2max: Vo2maxSummary | None, mock_send: MagicMock) -> str:
    send_daily_briefing(None, vo2max=vo2max, settings=_settings())
    return str(mock_send.call_args[0][2])


@patch("mycoach.email.sender.send_email", return_value=True)
def _unavailable_html(vo2max: Vo2maxSummary | None, mock_send: MagicMock) -> str:
    send_briefing_unavailable(
        day="2026-12-01",
        failures=3,
        is_broken=True,
        can_still_retry=False,
        vo2max=vo2max,
        settings=_settings(),
    )
    return str(mock_send.call_args[0][2])


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _weeks(html: str) -> list[str]:
    """Each strip cell's text: its value (or a dash) and the week's last day."""
    cells = re.findall(r'<td class="vo-col[^"]*"[^>]*>(.*?)</td>', html, re.S)
    return [_text(c).strip() for c in cells]


def _chips(html: str) -> list[str]:
    return [
        f"{m.group(1)} {m.group(2).strip()}"
        for m in re.finditer(r'class="chip c-([\w-]+) vo-chip"[^>]*>([^<]*)<', html)
    ]


RISING = (44.0, 45.0, 45.0, 46.0, 46.5, 47.0, None, 47.5)


def test_the_block_shows_the_latest_value_and_a_strip_of_eight_weeks() -> None:
    html = _briefing_html(_summary(*RISING))

    assert "Latest weekly mean: 47.5 ml/kg/min" in _text(html)
    assert _weeks(html) == [
        "44.0 12 Oct",
        "45.0 19 Oct",
        "45.0 26 Oct",
        "46.0 2 Nov",
        "46.5 9 Nov",
        "47.0 16 Nov",
        "– 23 Nov",
        "47.5 30 Nov",
    ]


def test_a_rise_is_a_green_chip_with_the_change() -> None:
    chips = _chips(_briefing_html(_summary(*RISING)))

    assert chips == ["neutral 4-week avg 47.0", "good ↑ 2.0 vs previous 4 weeks"]


def test_a_fall_is_an_amber_chip() -> None:
    chips = _chips(_briefing_html(_summary(*[48.0] * 4, *[46.5] * 4)))

    assert "warm ↓ 1.5 vs previous 4 weeks" in chips


def test_a_change_within_one_unit_reads_steady() -> None:
    chips = _chips(_briefing_html(_summary(*[45.0] * 4, *[45.6] * 4)))

    assert chips == ["neutral 4-week avg 45.6", "info Steady vs previous 4 weeks"]


def test_without_a_trend_the_block_says_it_is_still_building() -> None:
    html = _briefing_html(_summary(None, None, None, None, None, None, 46.0, 47.0))

    assert "Latest weekly mean: 47.0 ml/kg/min" in _text(html)
    assert _chips(html) == []
    assert "Trend still building" in _text(html)


def test_no_readings_or_no_summary_means_no_block() -> None:
    for vo2max in (_summary(*[None] * 8), None):
        html = _briefing_html(vo2max)
        assert "VO2max" not in html
        assert _weeks(html) == []


def test_the_block_uses_no_images_or_svg() -> None:
    html = _briefing_html(_summary(*RISING)).lower()

    assert "<svg" not in html
    assert "<img" not in html


def test_the_no_briefing_email_carries_the_block_too() -> None:
    html = _unavailable_html(_summary(*RISING))

    assert len(_weeks(html)) == 8
    assert "Latest weekly mean: 47.5 ml/kg/min" in _text(html)
    assert "VO2max" not in _unavailable_html(None)


def test_the_email_and_the_prompt_show_the_same_numbers() -> None:
    summary = _summary(44.0, 45.0, 45.1, 46.0, 46.25, 47.0, None, 47.55)
    html = _text(_briefing_html(summary))
    prompt = daily_briefing_variables(
        health_today={}, health_trends=[], recent_activities=[], vo2max=summary
    )["vo2max_summary"]

    for number in ("47.6", "46.3", "47.0", "45.0", "45.1"):  # latest, weeks, 4-week avg
        assert number in html
        assert number in prompt
    assert "↑ 2.0 vs previous 4 weeks" in html  # (46.3 + 47.0 + 47.6) / 3 = 47.0; - 45.0
    assert "Change: +2.0 (up)" in prompt
