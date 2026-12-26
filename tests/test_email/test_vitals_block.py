"""The Vitals check block of the briefing email (#319)."""

import re
from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from mycoach.coaching.life_context import Episode
from mycoach.coaching.vitals_check import PossibleCause, VitalsCheck, check_vitals
from mycoach.config import get_settings
from mycoach.email import fixtures
from mycoach.email.fixtures import fixture
from mycoach.email.vitals_views import UNEXPLAINED, question_banner, vitals_view
from mycoach.models.life_context import EpisodeKind, IllnessSeverity

DAY = date(2026, 11, 18)


def _check(**last_night: Any) -> VitalsCheck:
    found = fixtures._vitals(**last_night)
    assert found is not None
    return found


def _summary(check: VitalsCheck) -> str | None:
    view = vitals_view(check, get_settings())
    assert view is not None
    return view.summary


def _text(html: str) -> str:
    body = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", body).split())


@pytest.mark.parametrize(
    ("last_night", "summary"),
    [
        ({}, "Vitals: all in your usual range"),
        ({"breathing": 16.0}, "Vitals: Breathing rate outside your usual range"),
        (
            {"breathing": None},
            "2 of 3 vitals read · none outside your usual range · breathing rate: no reading",
        ),
        (
            {"hrv_low_upper": None, "resting_hr": 50},
            "2 of 3 vitals read · Resting HR outside your usual range · HRV: building baseline",
        ),
        (
            {"breathing": None, "resting_hr": None, "hrv_ms": None},
            "0 of 3 vitals read · resting HR: no reading · HRV: no reading"
            " · breathing rate: no reading",
        ),
    ],
)
def test_the_summary_never_claims_more_than_was_read(
    last_night: dict[str, Any], summary: str
) -> None:
    assert _summary(_check(**last_night)) == summary


def test_a_ramp_back_says_recovery_may_not_be_complete() -> None:
    ill = Episode(
        1,
        EpisodeKind.ILLNESS,
        date(2026, 11, 13),
        date(2026, 11, 17),
        severity=IllnessSeverity.SICK,
    )
    nights = [
        *fixtures._USUAL_NIGHTS[:-1],
        replace(fixtures._USUAL_NIGHTS[-1], resting_hr=50, hrv_ms=55),
    ]
    check = check_vitals(nights, DAY, episodes=[ill])
    assert check is not None
    assert question_banner(check) is None
    assert (_summary(check) or "").endswith("recovery may not be complete")


@pytest.mark.parametrize(
    ("causes", "text"),
    [
        ((), UNEXPLAINED),
        ((PossibleCause.TRAVEL,), "Your trip could explain it too."),
        (
            (PossibleCause.TRAVEL, PossibleCause.HARD_SESSION),
            "Your trip and yesterday's hard session could explain it too.",
        ),
    ],
)
def test_the_question_names_what_else_could_explain_it(
    causes: tuple[PossibleCause, ...], text: str
) -> None:
    banner = question_banner(replace(_check(resting_hr=50, hrv_ms=55), causes=causes))
    assert banner is not None
    assert banner.title == "Feeling ill?"
    assert banner.body == (f"Resting HR and HRV were outside your usual range last night. {text}")


def test_the_summary_is_left_to_the_question_unless_a_reading_is_missing() -> None:
    assert _summary(_check(resting_hr=50, hrv_ms=55)) is None
    summary = _summary(_check(resting_hr=50, hrv_ms=55, breathing=None))
    assert summary is not None
    assert summary.startswith("2 of 3 vitals read")


def test_asking_leads_the_email_and_the_readings_appear_once() -> None:
    html = fixture("daily_briefing", "vitals_asking").render().html
    text = _text(html)
    assert text.index("Feeling ill?") < text.index("Today's readiness")
    for once in ("Feeling ill?", "last night 55 ms", "7 above avg", "Breathing 16 a minute"):
        assert text.count(once) == 1, once
    assert "below your low threshold of 62 ms" in text
    assert "/?log=illness&amp;from=2026-11-18#life-context" in html  # no last day: still ill


def test_a_usual_morning_keeps_the_block_in_last_night_without_a_breathing_line() -> None:
    text = _text(fixture("daily_briefing").render().html)
    assert "Feeling ill?" not in text
    assert text.index("Last night") < text.index("Vitals: all in your usual range")
    assert text.count("Resting HR 43 bpm 7-day avg") <= 1
    assert "Breathing" not in text


def test_one_off_is_marked_with_its_usual_range_and_not_asked_about() -> None:
    text = _text(fixture("daily_briefing", "vitals_one_off").render().html)
    assert "Breathing 16 a minute asleep, usual 12.5–14.5" in text
    assert "Feeling ill?" not in text


def test_without_a_check_the_hrv_and_resting_hr_lines_still_show() -> None:
    briefing = fixture("daily_briefing")
    text = _text(replace(briefing, inputs={**briefing.inputs, "vitals": None}).render().html)
    assert "Vitals" not in text
    assert "HRV 74 ms 7-day avg" in text
    assert "bpm 7-day avg" in text
