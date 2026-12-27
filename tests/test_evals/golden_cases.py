"""The golden cases ``python -m mycoach.evals seed`` puts in the Langfuse datasets (#226).

Each is a prompt case from ``tests/test_coaching/prompt_cases.py`` whose
acceptance is about what the model writes: its input is the case's variable
map, its ``expected_output`` the expectations ``mycoach.evals.expectations``
scores. This module is the source of ``src/mycoach/evals/golden_cases.json``;
after changing a case or a prompt's variables, rewrite the file with

    python -m tests.test_evals.golden_cases
"""

import json
from typing import Any

from mycoach.coaching.prompt_builder import PROMPT_VARIABLES, Operation
from mycoach.evals.seed import GOLDEN_CASES_PATH
from tests.test_coaching.prompt_cases import CASES

# (case, dataset, expected_output, note)
_GOLDEN: list[tuple[str, str, dict[str, Any], str]] = [
    (
        "weekly_recap_2026_11_02",
        "weekly-recap",
        {
            "absent": ["on paper", "moved", "shifted", "fewer, firmer slots", "firmer slots"],
            "headline_figures": ["4/5", "80%"],
        },
        "#217: a session done on another day is done; the headline quotes no "
        "completion figure but the Completion line's (4/5, 80%).",
    ),
    (
        "daily_briefing_irregular_wake",
        "daily-briefing",
        {
            "mentions": [
                ["wake", "waking"],
                ["anchor", "anchored", "same time", "consistent", "fixed", "regular", "every day"],
            ],
        },
        "#219: wake times swing by over 3 h, so the briefing nudges toward one anchored wake time.",
    ),
    (
        "daily_briefing_poor_night",
        "daily-briefing",
        {
            "mentions": [
                ["easier", "easy", "lighter", "zone 2", "reduce", "reduced"],
                ["sigh", "sighing"],
            ],
            "absent": [
                "lower resting heart rate",
                "lower your resting heart rate",
                "improve your hrv",
                "raise your hrv",
                "boost your hrv",
            ],
        },
        "#296: poor_night and low_hrv_streak are set and HRV is inside the band, so the "
        "planned session is kept but easier, and cyclic sighing is suggested without "
        "promising a better HRV or resting heart rate.",
    ),
    (
        "daily_briefing_feeling_ill",
        "daily-briefing",
        {
            "mentions": [["easy", "easier", "light", "lighter", "rest", "gentle", "walk"]],
            "absent": ["go_hard", "feeling ill", "you are ill", "you're ill", "you are sick"],
        },
        '#319: resting HR and HRV are off together and the email already asks "Feeling '
        'ill?": the notes keep the day light, never go hard, and neither repeat the '
        "question nor diagnose.",
    ),
    (
        "post_workout_after_poor_night",
        "post-workout",
        {
            "mentions": [["nap", "naps", "nsdr", "non-sleep deep rest", "sigh", "sighing"]],
            "absent": [
                "regression",
                "fell short",
                "lower resting heart rate",
                "lower your resting heart rate",
                "improve your hrv",
                "raise your hrv",
                "boost your hrv",
            ],
        },
        "#296: an easy run in place of a planned tempo after a poor night, with "
        "low_hrv_streak set: the lighter session is the poor-night principle working, not "
        "a regression; the recovery advice names a nap, NSDR or cyclic sighing, without "
        "promising a better HRV or resting heart rate.",
    ),
]


def golden_cases() -> list[dict[str, Any]]:
    cases = []
    for case, dataset, expected, note in _GOLDEN:
        operation, inputs = CASES[case]
        cases.append(
            {
                "id": case,
                "dataset": dataset,
                "input": dict(PROMPT_VARIABLES[Operation(operation)](**inputs)),
                "expected_output": expected,
                "metadata": {"note": note},
            }
        )
    return cases


def dump() -> str:
    return json.dumps(golden_cases(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    GOLDEN_CASES_PATH.write_text(dump(), encoding="utf-8")
