"""``python -m mycoach.evals seed``: the golden cases into the Langfuse datasets (#226)."""

from typing import Any

from mycoach.coaching.prompt_builder import Operation, compile_prompt
from mycoach.evals.cli import main
from mycoach.evals.harness import operation_for_dataset
from mycoach.evals.seed import GOLDEN_CASES_PATH, load_golden_cases
from tests.fake_langfuse import FakeLangfuseAPI, langfuse_over
from tests.test_evals.golden_cases import dump
from tests.test_evals.test_harness import settings


def seed(fake: FakeLangfuseAPI) -> int:
    with langfuse_over(fake) as client:
        return main(["seed"], settings=settings(), langfuse=client)


def items(fake: FakeLangfuseAPI, dataset: str) -> dict[str, dict[str, Any]]:
    return {i["id"]: i for i in fake.datasets[dataset]}


class TestGoldenCases:
    def test_the_bundled_file_matches_the_prompt_cases(self) -> None:
        # Fails after a prompt-case or variable change: rewrite the file with
        # ``python -m tests.test_evals.golden_cases``.
        assert GOLDEN_CASES_PATH.read_text(encoding="utf-8") == dump()

    def test_each_case_compiles_its_datasets_prompt(self) -> None:
        for case in load_golden_cases():
            operation = operation_for_dataset(case.dataset)
            compile_prompt(Operation(operation), case.input)


class TestSeed:
    def test_the_recap_and_briefing_cases_land_in_their_datasets(self) -> None:
        fake = FakeLangfuseAPI()

        assert seed(fake) == 0

        recap = items(fake, "weekly-recap")["weekly_recap_2026_11_02"]
        assert recap["input"]["week_start"] == "2026-11-02"
        assert "Completion: 4/5" in recap["input"]["plan_adherence"]
        assert recap["expectedOutput"]["headline_figures"] == ["4/5", "80%"]
        assert "moved" in recap["expectedOutput"]["absent"]
        briefing = items(fake, "daily-briefing")["daily_briefing_irregular_wake"]
        assert "irregular" in briefing["input"]["sleep_regularity_summary"]
        assert briefing["expectedOutput"]["mentions"]

    def test_the_poor_night_post_workout_case_lands_in_its_dataset(self) -> None:
        """#296: the post-workout prompt gets the workout day's recovery flags."""
        fake = FakeLangfuseAPI()

        seed(fake)

        [case] = items(fake, "post-workout").values()
        assert case["id"] == "post_workout_after_poor_night"
        assert "- poor_night: yes" in case["input"]["recovery_flags"]
        assert "- low_hrv_streak: yes" in case["input"]["recovery_flags"]
        assert "regression" in case["expectedOutput"]["absent"]
        assert case["expectedOutput"]["mentions"]

    def test_seeding_again_updates_the_items_in_place(self) -> None:
        fake = FakeLangfuseAPI()
        seed(fake)
        fake.datasets["weekly-recap"][0]["expectedOutput"] = {"absent": ["stale"]}

        seed(fake)

        [recap] = fake.datasets["weekly-recap"]
        assert recap["expectedOutput"]["headline_figures"] == ["4/5", "80%"]

    def test_items_already_in_a_dataset_are_kept(self) -> None:
        fake = FakeLangfuseAPI()
        fake.add_item("daily-briefing", {"health_data": "{}"})

        seed(fake)

        assert set(items(fake, "daily-briefing")) == {
            "item-1",
            "daily_briefing_irregular_wake",
            "daily_briefing_poor_night",
            "daily_briefing_feeling_ill",
        }

    def test_it_needs_no_llm_provider(self) -> None:
        fake = FakeLangfuseAPI()
        with langfuse_over(fake) as client:
            assert main(["seed"], settings=settings("claude_code"), langfuse=client) == 0
