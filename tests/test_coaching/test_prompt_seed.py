"""Seeding Langfuse with the bundled prompts, and the seeded prompts' parity."""

import logging
from collections.abc import Generator

import pytest
from langfuse import Langfuse

from mycoach.coaching.prompt_builder import PROMPT_VARIABLES, Operation, compile_prompt
from mycoach.coaching.prompt_store import LangfusePrompts, to_langfuse_template
from mycoach.tools.seed_langfuse_prompts import parse_label, seed_prompts
from tests.fake_langfuse import FakeLangfuseAPI, langfuse_over
from tests.test_coaching.prompt_cases import CASES

ALL_NAMES = [
    "mycoach/cardio-plan",
    "mycoach/daily-briefing",
    "mycoach/gym-adjustment",
    "mycoach/post-workout",
    "mycoach/weekly-recap",
]


@pytest.fixture
def fake() -> FakeLangfuseAPI:
    return FakeLangfuseAPI()


@pytest.fixture
def client(fake: FakeLangfuseAPI) -> Generator[Langfuse, None, None]:
    with langfuse_over(fake) as lf:
        yield lf


def test_seed_creates_version_1_of_each_prompt_labelled_production(
    fake: FakeLangfuseAPI, client: Langfuse
) -> None:
    created = seed_prompts(client)

    assert sorted(created) == ALL_NAMES
    assert sorted(fake.versions) == ALL_NAMES
    for history in fake.versions.values():
        [version] = history
        assert version["version"] == 1
        assert version["labels"] == ["production"]
        assert [m["role"] for m in version["prompt"]] == ["system", "user"]


def test_each_prompt_records_the_bundled_version_it_was_seeded_from(
    fake: FakeLangfuseAPI, client: Langfuse
) -> None:
    seed_prompts(client)

    sources = {name: history[0]["config"]["source"] for name, history in fake.versions.items()}
    assert sources["mycoach/post-workout"] == "bundled:v9"
    assert sources["mycoach/daily-briefing"] == "bundled:v10"


def test_seeding_twice_is_a_no_op(fake: FakeLangfuseAPI, client: Langfuse) -> None:
    seed_prompts(client)
    posts = sum(1 for r in fake.requests if r.method == "POST")

    assert seed_prompts(client) == []
    assert sum(1 for r in fake.requests if r.method == "POST") == posts


SEEDED_V2 = {"source": "bundled:v2"}


def test_seed_publishes_a_new_production_version_over_an_older_seeded_one(
    fake: FakeLangfuseAPI, client: Langfuse
) -> None:
    seed_prompts(client)
    fake.add(
        "mycoach/daily-briefing",
        [{"role": "system", "content": "old"}, {"role": "user", "content": "old {{health_data}}"}],
        config=SEEDED_V2,
    )

    published = seed_prompts(client)

    assert published == ["mycoach/daily-briefing"]
    history = fake.versions["mycoach/daily-briefing"]
    assert [v["version"] for v in history] == [1, 2, 3]
    assert history[-1]["labels"] == ["production"]
    assert history[-1]["prompt"] == history[0]["prompt"]
    assert history[-1]["config"] == {"source": "bundled:v10"}


def test_a_staging_seed_leaves_production_where_it_is(
    fake: FakeLangfuseAPI, client: Langfuse
) -> None:
    """#296 rollout: a new bundled version goes to staging; production moves by hand."""
    seed_prompts(client)
    fake.add(
        "mycoach/daily-briefing",
        [{"role": "system", "content": "old"}, {"role": "user", "content": "old {{health_data}}"}],
        config=SEEDED_V2,
    )

    published = seed_prompts(client, label="staging")

    assert "mycoach/daily-briefing" in published
    history = fake.versions["mycoach/daily-briefing"]
    assert [v["labels"] for v in history] == [[], ["production"], ["staging"]]
    assert history[-1]["prompt"] == history[0]["prompt"]
    assert seed_prompts(client, label="staging") == []


def test_a_staging_seed_labels_an_unchanged_version_too(
    fake: FakeLangfuseAPI, client: Langfuse
) -> None:
    """Every operation gets a staging version, so ``evals run --label staging`` covers
    all datasets; an unchanged prompt's latest version takes the label, no new version."""
    seed_prompts(client)
    posts = sum(1 for r in fake.requests if r.method == "POST")

    published = seed_prompts(client, label="staging")

    assert sorted(published) == ALL_NAMES
    assert sum(1 for r in fake.requests if r.method == "POST") == posts
    for history in fake.versions.values():
        assert [v["labels"] for v in history] == [["production", "staging"]]


def test_a_staging_seed_never_moves_production(fake: FakeLangfuseAPI, client: Langfuse) -> None:
    """Production pinned to an older version stays there while staging takes the latest."""
    seed_prompts(client)
    name = "mycoach/cardio-plan"
    messages = [
        {"role": m["role"], "content": m["content"]} for m in fake.versions[name][0]["prompt"]
    ]
    fake.add(name, messages, labels=[], config={"source": "bundled:v5"})

    seed_prompts(client, label="staging")

    assert [v["labels"] for v in fake.versions[name]] == [["production"], ["staging"]]


def test_the_seed_command_takes_a_label() -> None:
    assert parse_label([]) == "production"
    assert parse_label(["--label", "staging"]) == "staging"


def test_seed_never_publishes_over_a_version_edited_in_the_langfuse_ui(
    fake: FakeLangfuseAPI, client: Langfuse, caplog: pytest.LogCaptureFixture
) -> None:
    seed_prompts(client)
    fake.add(
        "mycoach/daily-briefing",
        [{"role": "system", "content": "tuned"}, {"role": "user", "content": "{{health_data}}"}],
    )

    with caplog.at_level(logging.WARNING):
        published = seed_prompts(client)

    assert published == []
    assert len(fake.versions["mycoach/daily-briefing"]) == 2
    assert "mycoach/daily-briefing" in caplog.text


def test_seed_leaves_a_staging_draft_from_the_ui_alone(
    fake: FakeLangfuseAPI, client: Langfuse
) -> None:
    fake.add("mycoach/weekly-recap", [{"role": "user", "content": "draft"}], labels=["staging"])

    published = seed_prompts(client)

    assert "mycoach/weekly-recap" not in published
    assert [v["labels"] for v in fake.versions["mycoach/weekly-recap"]] == [["staging"]]


def test_seed_leaves_a_prompt_alone_when_its_latest_version_matches_the_bundled_text(
    fake: FakeLangfuseAPI, client: Langfuse
) -> None:
    seed_prompts(client)
    # An operator moved production back to an older version; the latest
    # version still matches the bundled text, so nothing is published.
    fake.versions["mycoach/cardio-plan"][0]["labels"] = []

    assert seed_prompts(client) == []
    assert len(fake.versions["mycoach/cardio-plan"]) == 1


@pytest.mark.parametrize("case", sorted(CASES))
def test_seeded_prompts_compile_to_the_bundled_messages(
    case: str, fake: FakeLangfuseAPI, client: Langfuse
) -> None:
    seed_prompts(client)
    operation, inputs = CASES[case]
    variables = PROMPT_VARIABLES[Operation(operation)](**inputs)

    served = LangfusePrompts(client).serve(Operation(operation), variables)

    assert served.source == "langfuse"
    assert served.version == 1
    assert (served.system, served.user) == compile_prompt(Operation(operation), variables)


def test_conversion_unescapes_json_braces_and_doubles_placeholders() -> None:
    assert to_langfuse_template('{{\n  "a": {{"b": "{x}"}}\n}}\n{y}') == (
        '{\n  "a": {"b": "{{x}}"}\n}\n{{y}}'
    )
