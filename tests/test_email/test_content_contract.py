"""Every email against its content contract (#307): the sections it must carry, in
order, and the content each must show. The contract is data
(``src/mycoach/email/content_contract.toml``); these tests hold every fixture to it and
prove the check catches a missing, misplaced or emptied section in every email kind."""

import re
from pathlib import Path

import pytest

from mycoach.email import contract
from mycoach.email.fixtures import FIXTURES, EmailFixture, fixture
from mycoach.email.sender import _TEMPLATE_DIR

KINDS = sorted({f.kind for f in FIXTURES})


def _html(f: EmailFixture) -> str:
    return f.render().html


def _cut(html: str, name: str) -> str:
    """The email with every ``name`` section taken out."""
    for section in reversed([s for s in contract.sections(html) if s.name == name]):
        start, end = section.span
        html = html[:start] + html[end:]
    return html


def _swap(html: str, first: str, second: str) -> str:
    """The email with its first ``first`` and ``second`` sections traded places."""
    found = contract.sections(html)
    a = next(s for s in found if s.name == first)
    b = next(s for s in found if s.name == second)
    (a0, a1), (b0, b1) = a.span, b.span
    assert a1 <= b0
    return html[:a0] + html[b0:b1] + html[a1:b0] + html[a0:a1] + html[b1:]


@pytest.mark.parametrize("f", FIXTURES, ids=lambda f: f.name)
def test_every_fixture_meets_its_contract(f: EmailFixture) -> None:
    assert contract.check(f.kind, f.state, _html(f), f.inputs) == []


def test_sections_are_read_in_document_order_with_their_text() -> None:
    html = _html(fixture("no_availability"))

    found = contract.sections(html)

    assert [s.name for s in found] == ["hero", "cta", "footer"]
    assert found[0].text.startswith("Week of 2026-11-23 No plan generated")
    assert found[1].text == "Set your standing schedule →"


@pytest.mark.parametrize("kind", KINDS)
def test_a_missing_required_section_fails_the_contract(kind: str) -> None:
    f = fixture(kind)
    # The last required section before the CTA: the one most easily dropped unseen.
    name = [n for n in contract.load()[kind].required_in(f.state) if n not in ("cta", "footer")][-1]

    violations = contract.check(kind, f.state, _cut(_html(f), name), f.inputs)

    assert f"{kind}--{f.state}: required section {name!r} is missing" in violations


@pytest.mark.parametrize("kind", KINDS)
def test_a_section_out_of_order_fails_the_contract(kind: str) -> None:
    f = fixture(kind)
    present = [s.name for s in contract.sections(_html(f))]
    first, second = present[-3], present[-2]

    violations = contract.check(kind, f.state, _swap(_html(f), first, second), f.inputs)

    assert f"{kind}--{f.state}: section {first!r} comes after {second!r}" in violations


def test_a_coach_note_missing_from_its_section_fails_the_contract() -> None:
    f = fixture("post_workout")
    html = _html(f).replace("Protein + carbs within 2 h", "Eat something")

    violations = contract.check(f.kind, f.state, html, f.inputs)

    assert violations == [
        "post_workout--default: section 'recovery' does not show content.recovery "
        "('Protein + carbs within 2 h · light shoulder mobility')"
    ]


def test_a_shown_note_in_the_wrong_section_fails_the_contract() -> None:
    f = fixture("daily_briefing")
    inputs = dict(f.inputs, content=dict(f.inputs["content"], sleep_note="Bed 22:00–22:30"))

    violations = contract.check(f.kind, f.state, _html(f), inputs)

    assert violations == [
        "daily_briefing--default: section 'last_night' does not show content.sleep_note "
        "('Bed 22:00–22:30')"
    ]


def test_a_section_the_contract_does_not_know_fails_it() -> None:
    f = fixture("garmin_auth_failed")
    html = _html(f).replace('data-section="cta"', 'data-section="promo"', 1)

    assert "garmin_auth_failed--default: section 'promo' is not in the contract" in (
        contract.check(f.kind, f.state, html, f.inputs)
    )


def test_the_contract_covers_every_email_kind_and_names_only_real_sections() -> None:
    loaded = contract.load()
    template_names = set(
        re.findall(r'name="(\w+)"', " ".join(p.read_text() for p in _TEMPLATE_DIR.rglob("*.html")))
    )

    assert set(loaded) == set(KINDS)
    for kind in loaded.values():
        assert set(kind.sections) <= template_names | {"hero", "cta", "footer"}
        for state in {f.state for f in FIXTURES if f.kind == kind.kind}:
            assert set(kind.required_in(state)) <= set(kind.sections)


def test_the_contract_is_a_data_file_in_the_package() -> None:
    assert Path(contract.__file__).with_name("content_contract.toml") == contract.CONTRACT_PATH
    assert contract.CONTRACT_PATH.is_file()
