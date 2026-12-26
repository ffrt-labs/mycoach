"""The compile step renders an operation's variable map into model messages.

Golden files were captured from the string builders before they were split
into variable maps (#171); the compiled messages must match them exactly.
One intended change since: the post-workout output schema has single braces
(#174), where the old builder leaked str.format's doubled ones to the model.
And the system message now ends with the coaching principles (#219).
An operation on the structured-output contract (prompt v5, #238) compiles
from ``prompts/v5`` and its system message is ``system_v5.txt``; so does the
daily briefing's ``prompts/v6``, which adds ``vo2max_summary`` (#200),
``prompts/v7``, which adds ``sleep_regularity_summary`` (#202), and ``prompts/v8``,
which adds ``zone2_summary`` (#203). ``prompts/v9`` adds ``recovery_flags`` to the
daily briefing and the post-workout prompt (#296), and ``prompts/v10`` adds
``strength_minutes`` to the weekly recap (#320) and ``vitals_check`` to the daily
briefing (#319).
"""

import json
from pathlib import Path
from string import Formatter

import pytest

from mycoach.coaching.email_schemas import (
    CardioPlanV5,
    DailyBriefingEmail,
    PostWorkoutEmail,
    WeeklyRecapEmail,
)
from mycoach.coaching.prompt_builder import (
    PROMPT_VARIABLES,
    Operation,
    bundled_version,
    compile_prompt,
    get_system_prompt,
    operation_template,
)
from mycoach.coaching.strict_schema import strict_json_schema
from tests.test_coaching.prompt_cases import CASES

GOLDEN = Path(__file__).parent / "golden_prompts"


@pytest.mark.parametrize("case", sorted(CASES))
def test_compiled_messages_match_pre_refactor_builders(case: str) -> None:
    operation, inputs = CASES[case]
    variables = PROMPT_VARIABLES[Operation(operation)](**inputs)

    messages = compile_prompt(Operation(operation), variables)

    system = "system.txt" if bundled_version(Operation(operation)) == "v4" else "system_v5.txt"
    assert messages.system == (GOLDEN / system).read_text()
    assert messages.user == (GOLDEN / f"{case}.txt").read_text()


def test_every_operation_is_covered_by_a_golden_case() -> None:
    assert {Operation(op) for op, _ in CASES.values()} == set(Operation)


@pytest.mark.parametrize("operation", list(Operation))
def test_variable_map_holds_only_strings(operation: Operation) -> None:
    """The map is what tracing records as generation input, so it must be plain text."""
    inputs = next(kw for op, kw in CASES.values() if op == operation)
    variables = PROMPT_VARIABLES[operation](**inputs)
    assert variables
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in variables.items())


def _placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(template) if name}


@pytest.mark.parametrize("operation", list(Operation))
def test_published_v3_keeps_its_variable_set(operation: Operation) -> None:
    """ADR 0003: adding a variable makes a new bundled version (v4), so v3
    keeps the variables it was seeded with."""
    v3 = _placeholders(operation_template(operation, "v3"))
    v4 = _placeholders(operation_template(operation, "v4"))
    assert not v3 & {"open_this_week", "life_context"}
    assert v4 - v3 <= {"open_this_week", "life_context"}


def test_each_operation_is_bundled_on_its_version() -> None:
    assert {op: bundled_version(op) for op in Operation} == {
        Operation.DAILY_BRIEFING: "v10",
        Operation.GYM_ADJUSTMENT: "v4",
        Operation.CARDIO_PLAN: "v5",
        Operation.POST_WORKOUT: "v9",
        Operation.WEEKLY_RECAP: "v10",
    }


def test_v5_post_workout_keeps_the_v4_variables() -> None:
    """A Langfuse version still on v4 text compiles against the same map."""
    assert _placeholders(operation_template(Operation.POST_WORKOUT, "v5")) == _placeholders(
        operation_template(Operation.POST_WORKOUT, "v4")
    )


def test_the_v5_post_workout_prompt_carries_its_strict_schema() -> None:
    """The schema reaches every provider as prompt text; claude_code has nothing else."""
    _, inputs = CASES["post_workout_swim_unplanned"]
    variables = PROMPT_VARIABLES[Operation.POST_WORKOUT](**inputs)

    messages = compile_prompt(Operation.POST_WORKOUT, variables)

    assert json.loads(variables["output_schema"]) == strict_json_schema(PostWorkoutEmail)
    assert variables["output_schema"] in messages.user


def test_the_v5_system_message_keeps_observed_numbers_out_of_coach_notes() -> None:
    _, inputs = CASES["post_workout_swim_unplanned"]
    variables = PROMPT_VARIABLES[Operation.POST_WORKOUT](**inputs)

    system = compile_prompt(Operation.POST_WORKOUT, variables).system

    assert (
        "Never write an observed or derived number, count or status that the context "
        "does not contain; never compute a completion figure." in " ".join(system.split())
    )


def test_the_v5_cardio_plan_prompt_carries_its_strict_schema() -> None:
    """#243: the cardio plan answers in Blocks, not a free-text description."""
    _, inputs = CASES["cardio_plan_full"]
    variables = PROMPT_VARIABLES[Operation.CARDIO_PLAN](**inputs)

    messages = compile_prompt(Operation.CARDIO_PLAN, variables)

    assert json.loads(variables["output_schema"]) == strict_json_schema(CardioPlanV5)
    assert variables["output_schema"] in messages.user
    assert '"description"' not in messages.user


def test_v5_cardio_plan_adds_only_its_output_schema() -> None:
    assert _placeholders(operation_template(Operation.CARDIO_PLAN, "v5")) == _placeholders(
        operation_template(Operation.CARDIO_PLAN, "v4")
    ) | {"output_schema"}


def test_missing_variable_fails_to_compile() -> None:
    with pytest.raises(KeyError):
        compile_prompt(Operation.CARDIO_PLAN, {"cardio_slots": "x"})


def test_the_v5_recap_prompt_carries_its_strict_schema() -> None:
    _, inputs = CASES["weekly_recap_2026_11_02"]
    variables = PROMPT_VARIABLES[Operation.WEEKLY_RECAP](**inputs)

    messages = compile_prompt(Operation.WEEKLY_RECAP, variables)

    assert json.loads(variables["output_schema"]) == strict_json_schema(WeeklyRecapEmail)
    assert variables["output_schema"] in messages.user


def test_the_v5_recap_prompt_lists_session_and_exercise_ids() -> None:
    """Session notes join by session id and lift notes by Exercise ID (#242)."""
    _, inputs = CASES["weekly_recap_2026_11_02"]
    user = compile_prompt(
        Operation.WEEKLY_RECAP, PROMPT_VARIABLES[Operation.WEEKLY_RECAP](**inputs)
    ).user

    assert "- Squat [gym] — done Wednesday (planned Monday) [session_id: 1]" in user
    assert "Barbell Squat [exercise_id: D04AC939]: 100kg×5 RPE8" in user


# --- Daily briefing on v5 (#241) -------------------------------------------------------


def test_the_v5_briefing_prompt_carries_its_strict_schema() -> None:
    _, inputs = CASES["daily_briefing_full"]
    variables = PROMPT_VARIABLES[Operation.DAILY_BRIEFING](**inputs)

    messages = compile_prompt(Operation.DAILY_BRIEFING, variables)

    assert json.loads(variables["output_schema"]) == strict_json_schema(DailyBriefingEmail)
    assert variables["output_schema"] in messages.user


def test_the_briefing_prompt_names_each_open_session_by_its_id() -> None:
    """An option links to an open session by id; the email renders the rest from it."""
    _, inputs = CASES["daily_briefing_full"]
    variables = PROMPT_VARIABLES[Operation.DAILY_BRIEFING](**inputs)

    assert (
        "- id 1 · Monday: Squat Day [gym] (60 min), planned day passed"
        in (variables["open_this_week"])
    )
    assert (
        "- id 3 · Wednesday: Pull Day [gym] (60 min), planned for today"
        in (variables["open_this_week"])
    )


def test_the_v5_briefing_keeps_the_v4_variables_and_adds_its_schema() -> None:
    assert _placeholders(operation_template(Operation.DAILY_BRIEFING, "v5")) == _placeholders(
        operation_template(Operation.DAILY_BRIEFING, "v4")
    ) | {"output_schema"}


def test_v6_briefing_adds_only_the_vo2max_summary_to_v5() -> None:
    """ADR 0003: a new variable is a new bundled version; v5 stays as seeded (#200)."""
    v5 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v5"))
    v6 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v6"))
    assert v6 - v5 == {"vo2max_summary"}
    assert v5 <= v6


def test_v6_keeps_the_v5_system_prompt() -> None:
    assert get_system_prompt("v6") == get_system_prompt("v5")


def test_v7_briefing_adds_only_the_sleep_regularity_summary_to_v6() -> None:
    """ADR 0003: a new variable is a new bundled version; v6 stays as seeded (#202)."""
    v6 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v6"))
    v7 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v7"))
    assert v7 - v6 == {"sleep_regularity_summary"}
    assert v6 <= v7


def test_v7_keeps_the_v5_system_prompt() -> None:
    assert get_system_prompt("v7") == get_system_prompt("v5")


def test_v8_briefing_adds_only_the_zone2_summary_to_v7() -> None:
    """ADR 0003: a new variable is a new bundled version; v7 stays as seeded (#203)."""
    v7 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v7"))
    v8 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v8"))
    assert v8 - v7 == {"zone2_summary"}
    assert v7 <= v8


def test_v8_keeps_the_v5_system_prompt() -> None:
    assert get_system_prompt("v8") == get_system_prompt("v5")


def test_v9_briefing_adds_only_the_recovery_flags_to_v8() -> None:
    """ADR 0003: a new variable is a new bundled version; v8 stays as seeded (#296)."""
    v8 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v8"))
    v9 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v9"))
    assert v9 - v8 == {"recovery_flags"}
    assert v8 <= v9


def test_v9_post_workout_adds_only_the_recovery_flags_to_v5() -> None:
    v5 = _placeholders(operation_template(Operation.POST_WORKOUT, "v5"))
    v9 = _placeholders(operation_template(Operation.POST_WORKOUT, "v9"))
    assert v9 - v5 == {"recovery_flags"}
    assert v5 <= v9


def test_v10_recap_adds_only_the_strength_minutes_to_v5() -> None:
    """ADR 0003: a new variable is a new bundled version; v5 stays as seeded (#320)."""
    v5 = _placeholders(operation_template(Operation.WEEKLY_RECAP, "v5"))
    v10 = _placeholders(operation_template(Operation.WEEKLY_RECAP, "v10"))
    assert v10 - v5 == {"strength_minutes"}
    assert v5 <= v10


def test_v10_briefing_adds_only_the_vitals_check_to_v9() -> None:
    """ADR 0003: a new variable is a new bundled version; v9 stays as seeded (#319)."""
    v9 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v9"))
    v10 = _placeholders(operation_template(Operation.DAILY_BRIEFING, "v10"))
    assert v10 - v9 == {"vitals_check"}
    assert v9 <= v10


def test_v10_keeps_the_v5_system_prompt() -> None:
    assert get_system_prompt("v10") == get_system_prompt("v5")


def test_v9_keeps_the_v5_system_prompt() -> None:
    assert get_system_prompt("v9") == get_system_prompt("v5")


@pytest.mark.parametrize("operation", [Operation.DAILY_BRIEFING, Operation.POST_WORKOUT])
def test_the_v9_prompts_tell_the_coach_a_flag_is_computed_not_inferred(
    operation: Operation,
) -> None:
    template = " ".join(operation_template(operation, "v9").split())

    assert "## Recovery flags" in template
    assert "A flag that says no or unknown triggers nothing" in template
    assert "never work a flag out from the health data yourself" in template


def test_the_v9_briefing_reads_the_low_hrv_streak_from_its_flag() -> None:
    """v8 asked the model to count days below the Low threshold itself."""
    v9 = operation_template(Operation.DAILY_BRIEFING, "v9")

    assert "3+ days below the Low threshold" not in v9
    assert "Low status, or low_hrv_streak yes, means a recovery block" in v9


def test_the_v9_briefing_sends_post_meal_walks_through_the_steps_flag() -> None:
    v9 = operation_template(Operation.DAILY_BRIEFING, "v9")

    assert "When the steps block says Below target: yes, apply the post-meal walk principle" in v9
