"""``python -m mycoach.tools.render_emails`` (#307): every email kind and state, from
fixtures, written to the outbox the same way every run."""

from pathlib import Path

import pytest

from mycoach.coaching.email_schemas import (
    DailyBriefingEmail,
    PlanNotes,
    PostWorkoutEmail,
    WeeklyRecapEmail,
)
from mycoach.email import gallery
from mycoach.email.fixtures import FIXTURES, EmailFixture, fixture
from mycoach.tools import render_emails

KINDS_AND_STATES = {
    ("daily_briefing", "default"),
    ("daily_briefing", "vitals_asking"),
    ("daily_briefing", "vitals_one_off"),
    ("daily_briefing", "vitals_missing"),
    ("post_workout", "default"),
    ("weekly_plan", "default"),
    ("weekly_recap", "default"),
    ("weekly_recap", "nothing_logged"),
    ("briefing_unavailable", "default"),
    ("no_availability", "default"),
    ("garmin_auth_failed", "default"),
}


def _files(directory: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(directory.iterdir())}


def test_there_is_a_fixture_for_every_kind_and_state_the_issue_names() -> None:
    assert {(f.kind, f.state) for f in FIXTURES} == KINDS_AND_STATES


def test_a_fixture_is_found_by_kind_and_state() -> None:
    recap = fixture("weekly_recap", "nothing_logged")

    assert (recap.kind, recap.state) == ("weekly_recap", "nothing_logged")
    assert fixture("daily_briefing").state == "default"


def test_it_writes_one_file_per_kind_and_state(tmp_path: Path) -> None:
    assert render_emails.main(["--out", str(tmp_path)]) == 0

    assert set(_files(tmp_path)) == {f"{k}--{s}.html" for k, s in KINDS_AND_STATES} | {
        "gallery.html"
    }


def test_it_writes_the_component_gallery_next_to_the_emails(tmp_path: Path) -> None:
    """The gallery (#308) is a page, not an email: no subject comment."""
    render_emails.main(["--out", str(tmp_path)])

    assert (tmp_path / "gallery.html").read_text(encoding="utf-8") == gallery.render_gallery()


def test_the_files_are_byte_identical_between_runs(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"

    render_emails.main(["--out", str(first)])
    render_emails.main(["--out", str(second)])
    render_emails.main(["--out", str(second)])  # a rerun overwrites, never adds files

    assert _files(first) == _files(second)


def test_each_file_is_the_rendered_email_under_its_subject(tmp_path: Path) -> None:
    render_emails.main(["--out", str(tmp_path)])

    written = (tmp_path / "weekly_recap--nothing_logged.html").read_text(encoding="utf-8")
    email = fixture("weekly_recap", "nothing_logged").render()
    assert written.startswith("<!--\nSubject: MyCoach — Weekly Recap\n")
    assert written.endswith(email.html)


COACH_NOTES = {
    "daily_briefing": ("content", DailyBriefingEmail),
    "post_workout": ("content", PostWorkoutEmail),
    "weekly_recap": ("content", WeeklyRecapEmail),
    "weekly_plan": ("notes", PlanNotes),
}


@pytest.mark.parametrize("f", [f for f in FIXTURES if f.kind in COACH_NOTES], ids=lambda f: f.name)
def test_every_fixtures_coach_notes_meet_the_structured_output_contract(f: EmailFixture) -> None:
    """Notes that fail validation would render the email's fallback instead, silently."""
    argument, schema = COACH_NOTES[f.kind]

    schema.model_validate(f.inputs[argument])
