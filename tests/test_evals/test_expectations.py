"""Output expectations: what a golden item says the model must or must not write (#226)."""

from typing import Any

from mycoach.evals.expectations import expectation_evaluator

RECAP_EXPECTED = {
    "absent": ["on paper", "moved", "shifted", "fewer, firmer slots"],
    "headline_figures": ["4/5", "80%"],
}
BRIEFING_EXPECTED = {
    "mentions": [["wake"], ["anchor", "same time", "consistent", "fixed"]],
}


def recap(summary: str, *notes: str) -> dict[str, Any]:
    return {
        "parsed": {
            "headline": {"tone": "good", "summary": summary},
            "actions": [{"do": "Keep the long run on Sunday", "why": None}],
            "session_notes": [{"session_id": 1, "text": n} for n in notes],
            "analysis_md": "Solid week.",
        },
        "text": "{}",
    }


def scores(output: dict[str, Any], expected: Any) -> dict[str, Any]:
    return {e.name: e.value for e in expectation_evaluator(output=output, expected_output=expected)}


class TestAbsentPhrases:
    def test_a_recap_with_none_of_the_phrases_passes(self) -> None:
        out = recap("Strong week: every lift landed.", "Squat done Wednesday, all sets at RPE 8.")
        assert scores(out, RECAP_EXPECTED)["avoids_phrases"] == 1.0

    def test_a_phrase_anywhere_in_the_coach_notes_fails(self) -> None:
        out = recap("Strong week.", "Squat MOVED to Wednesday.")
        assert scores(out, RECAP_EXPECTED)["avoids_phrases"] == 0.0

    def test_a_phrase_split_over_extra_spaces_still_counts(self) -> None:
        out = recap("Plan fewer,  firmer   slots next week.")
        assert scores(out, RECAP_EXPECTED)["avoids_phrases"] == 0.0

    def test_a_phrase_inside_another_word_does_not_count(self) -> None:
        out = recap("Fatigue removed by the deload.")
        assert scores(out, RECAP_EXPECTED)["avoids_phrases"] == 1.0

    def test_field_names_are_not_searched(self) -> None:
        out = recap("Good week.")
        out["parsed"]["moved"] = None
        assert scores(out, {"absent": ["moved"]})["avoids_phrases"] == 1.0


class TestHeadlineFigures:
    def test_a_headline_with_no_figure_passes(self) -> None:
        assert scores(recap("Steady week."), RECAP_EXPECTED)["headline_completion"] == 1.0

    def test_a_headline_quoting_the_completion_line_passes(self) -> None:
        out = recap("4 of 5 done and 80% of the plan: a good week.")
        assert scores(out, RECAP_EXPECTED)["headline_completion"] == 1.0

    def test_a_headline_quoting_a_stricter_count_fails(self) -> None:
        out = recap("Only 2/5 on the planned day.")
        assert scores(out, RECAP_EXPECTED)["headline_completion"] == 0.0

    def test_a_headline_quoting_another_percentage_fails(self) -> None:
        assert scores(recap("40% on schedule."), RECAP_EXPECTED)["headline_completion"] == 0.0


class TestMentions:
    def test_every_group_matched_passes(self) -> None:
        out = {"parsed": {"sleep_note": "Anchor your wake time at 06:30, weekends too."}}
        assert scores(out, BRIEFING_EXPECTED)["mentions"] == 1.0

    def test_the_groups_must_match_in_the_same_note(self) -> None:
        out = {
            "parsed": {
                "sleep_note": "You woke at 09:40; wake time drifted.",
                "options": [{"why": "Keep a consistent warm-up."}],
            }
        }
        assert scores(out, BRIEFING_EXPECTED)["mentions"] == 0.0

    def test_a_group_with_no_match_fails(self) -> None:
        out = {"parsed": {"sleep_note": "Get to bed earlier tonight."}}
        assert scores(out, BRIEFING_EXPECTED)["mentions"] == 0.0


class TestWhatIsScored:
    def test_an_item_without_expectations_gets_no_scores(self) -> None:
        assert expectation_evaluator(output=recap("Good week."), expected_output=None) == []

    def test_only_the_expectations_an_item_states_are_scored(self) -> None:
        assert set(scores(recap("Good week."), {"absent": ["moved"]})) == {"avoids_phrases"}

    def test_an_answer_that_did_not_parse_fails_every_expectation(self) -> None:
        out = {"parsed": None, "text": "not json"}
        assert scores(out, {**RECAP_EXPECTED, **BRIEFING_EXPECTED}) == {
            "avoids_phrases": 0.0,
            "headline_completion": 0.0,
            "mentions": 0.0,
        }

    def test_scores_are_boolean(self) -> None:
        evaluations = expectation_evaluator(output=recap("Good."), expected_output=RECAP_EXPECTED)
        assert {e.data_type for e in evaluations} == {"BOOLEAN"}
