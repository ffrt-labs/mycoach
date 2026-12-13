"""Coaching principles from the Huberman Lab Neural Network Digest Vol. 1 (#219),
and from The Daily Blueprint since v2 (#296).

The principles ride in the shared system message, so every coaching operation
(daily briefing, weekly plan, post-workout, weekly recap) sees them, bundled or
seeded into Langfuse.
"""

import re

import pytest

from mycoach.coaching.prompt_builder import (
    PRINCIPLES_VERSION,
    PROMPT_VARIABLES,
    Operation,
    coaching_principles,
    compile_prompt,
)
from mycoach.coaching.prompt_store import langfuse_messages
from tests.test_coaching.prompt_cases import CASES


def _variables(operation: Operation) -> dict[str, str]:
    inputs = next(kw for op, kw in CASES.values() if op == operation)
    return PROMPT_VARIABLES[operation](**inputs)


@pytest.mark.parametrize("operation", list(Operation))
def test_every_operation_system_message_carries_the_principles(operation: Operation) -> None:
    system = compile_prompt(operation, _variables(operation)).system

    assert coaching_principles() in system
    assert "Neural Network Digest Vol. 1" in system
    assert "The Daily Blueprint" in system


@pytest.mark.parametrize("operation", list(Operation))
def test_the_langfuse_seed_carries_the_principles_too(operation: Operation) -> None:
    system = langfuse_messages(operation)[0]["content"]

    assert "Wake at the same time every day" in system


def test_irregular_wake_times_reach_the_briefing_with_the_anchoring_principle() -> None:
    """The evals case: the model sees both the swinging wake times and the
    principle that tells it to nudge toward one wake time."""
    operation, inputs = CASES["daily_briefing_irregular_wake"]
    prompt = compile_prompt(Operation(operation), PROMPT_VARIABLES[Operation(operation)](**inputs))

    for wake in ["09:40", "06:05", "10:15", "06:20"]:
        assert f"- Wake time: {wake}" in prompt.user
    assert "wake times in the health data vary by more than about 1 h" in prompt.system
    # Code, not the model, decides the swing is over the principle's 1 h trigger (#202).
    assert "Status: irregular" in prompt.user
    assert "Wake time SD: 112 min over 6 of 7 nights" in prompt.user
    assert "When the status is irregular, apply the wake-time principle" in prompt.user


def test_v1_principles_cover_the_tickets_in_list() -> None:
    """v1 stays as seeded: v2 is a new file (#296)."""
    text = coaching_principles("v1")

    for phrase in [
        "Wake at the same time every day",
        "8-10 h before bed",
        "Alcohol",
        "cool, dark",
        "under 90 min",
        "alert about 1 h before",
        "NSDR",
        "6-8 h after",
        "180-200 min",
        "perfect form",
        "Physiological sigh",
        "slow breathing",
        "Static stretching",
        "11 min per week",
        "End with cold",
        "50%",
        "3-7 days",
    ]:
        assert phrase in text, phrase


def test_a_jet_lag_principle_is_triggered_by_a_three_hour_time_zone_shift() -> None:
    """#221: the briefing flags jet lag on a trip of 3 h or more off the home clock."""
    text = coaching_principles()

    assert "Jet lag" in text
    assert "time-zone shift of 3 h or more" in text
    for phrase in ["destination", "caffeine cutoff on local time", "local morning or afternoon"]:
        assert phrase in text, phrase


def test_principles_never_recommend_supplements_or_doses() -> None:
    text = coaching_principles().lower()

    for banned in [
        "magnesium",
        "apigenin",
        "theanine",
        "glycine",
        "gaba",
        "alpha-gpc",
        "tyrosine",
        "whey",
        " mg",
        "5 g ",
    ]:
        assert banned not in text, banned
    assert "never recommend a supplement" in text


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_principles_have_no_template_braces(version: str) -> None:
    """The system message goes through the Langfuse template conversion untouched."""
    assert not re.search(r"[{}]", coaching_principles(version))


# --- v2: The Daily Blueprint (#296, docs/research/daily-blueprint.md) -------------------


def _v2_line(start: str) -> str:
    """The v2 principle line that contains ``start``."""
    return next(line for line in coaching_principles("v2").splitlines() if start in line)


def test_v2_is_the_principles_version_every_operation_gets() -> None:
    assert PRINCIPLES_VERSION == "v2"
    assert coaching_principles() == coaching_principles("v2")
    assert coaching_principles("v1") != coaching_principles("v2")


def test_v2_cites_both_sources() -> None:
    source = _v2_line("Source:")

    assert "Neural Network Digest Vol. 1" in source
    assert "The Daily Blueprint" in source


def test_v2_judges_habits_over_the_week_not_the_day() -> None:
    """Section 2.6: one missed morning or late night isn't worth a comment."""
    preamble = _v2_line("Habits are judged over the week")

    assert "Habits are judged over the week, not the day" in preamble
    assert "missed on most days of the week" in preamble


def test_v2_naps_are_short_and_under_60_min() -> None:
    """Section 2.1 replaces v1's contested "under 90 min"."""
    naps = _v2_line("Short naps")

    assert "10-20 min" in naps
    assert "under 60 min" in naps
    assert "90 min" not in coaching_principles("v2")


def test_v2_morning_light_minutes_are_rough_guides_with_no_trigger() -> None:
    light = _v2_line("outside light within 30-60 min of waking")

    for phrase in ["5-10 min", "10-15 min", "up to 30 min", "rough guides"]:
        assert phrase in light, phrase
    assert "never look straight at the sun" in light
    assert "no trigger" in light
    assert "When:" not in light


def test_v2_poor_night_principle_is_triggered_by_the_computed_flag() -> None:
    """Section 2.2: v1's poor-sleep half and its NSDR principle fold into one."""
    poor = _v2_line("After a poor night")

    assert "When: poor_night" in poor
    for phrase in [
        "within 1 h of the usual time",
        "outside light in the morning",
        "Zone 2 or reduced volume",
        "ideally in the morning",
        "only if HRV is also below the baseline band",
        "nap (10-20 min) or NSDR",
        "make the work up later in the week",
    ]:
        assert phrase in poor, phrase
    # Issue #296 item 4 is the decided wording: nothing beyond its steps.
    for phrase in ["protect the next night", "caffeine"]:
        assert phrase not in poor, phrase
    text = coaching_principles("v2")
    assert "Poor sleep or acute stress" not in text
    assert [line for line in text.splitlines() if "NSDR" in line] == [
        poor,
        _v2_line("Acute stress"),
    ]


def test_v2_keeps_the_acute_stress_wording() -> None:
    assert (
        "- Acute stress: consider skipping the session or substituting an easier one, and "
        "doing NSDR; make the work up later in the week." in coaching_principles("v2")
    )


def test_v2_cyclic_sighing_never_promises_hrv_or_resting_hr() -> None:
    """Section 2.3: Balban 2023 found no heart-rate change."""
    sighing = _v2_line("Cyclic sighing")

    assert "When: low_hrv_streak" in sighing
    assert "5 min a day" in sighing
    assert "couple of weeks" in sighing
    assert "associated with better mood and calmer breathing" in sighing
    assert "never promise a better HRV or a lower resting heart rate" in sighing
    assert "Stop suggesting it once the athlete says they do it" in sighing


def test_v2_post_meal_walks_close_a_steps_gap_and_stay_silent_at_target() -> None:
    """Section 2.4: no glucose numbers, and only below the target."""
    walks = _v2_line("soon after meals")

    assert "When: the steps block says Below target: yes" in walks
    assert "5-15 min" in walks
    assert "associated with" in walks
    assert "no glucose numbers" in walks
    assert "At or above the target, say nothing" in walks
    assert not re.search(r"mg/dl|mmol", walks.lower())
