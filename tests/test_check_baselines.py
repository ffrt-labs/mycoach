"""The screenshot baseline rule (#308): a change may update the email screenshot
baselines only together with a change to what they show, so a baseline can't be
re-recorded to make a failing comparison pass."""

import subprocess
from pathlib import Path

import pytest

from mycoach.tools import check_baselines
from mycoach.tools.check_baselines import violation

BASELINE = "e2e/visual/baselines/daily_briefing--default-desktop-light.png"


def test_a_change_without_baselines_passes() -> None:
    assert violation(["src/mycoach/email/templates/daily_briefing.html", "README.md"]) is None


@pytest.mark.parametrize(
    "source",
    [
        "src/mycoach/email/templates/weekly_plan.html",
        "src/mycoach/email/templates/components/_notice.html",
        "src/mycoach/email/templates/gallery.html",
        "src/mycoach/email/design_tokens.py",
        "src/mycoach/email/fixtures.py",
        "src/mycoach/email/briefing_views.py",
        "e2e/visual/test_email_screenshots.py",
    ],
)
def test_baselines_may_change_with_a_template_component_token_or_fixture(source: str) -> None:
    assert violation([BASELINE, source]) is None


def test_baselines_alone_break_the_rule() -> None:
    message = violation([BASELINE, "e2e/visual/baselines/gallery-phone-dark.png"])

    assert message is not None
    assert BASELINE in message


def test_baselines_with_unrelated_changes_break_the_rule() -> None:
    assert violation([BASELINE, "README.md", "src/mycoach/api/plan.py"]) is not None


def test_a_baseline_never_counts_as_its_own_reason() -> None:
    assert violation([BASELINE, "e2e/visual/baselines/BROWSER"]) is not None


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "t")
    for path in (BASELINE, "src/mycoach/email/design_tokens.py"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("v1")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "checkout", "-q", "-b", "pr")
    return tmp_path


def _commit(repo: Path, *paths: str) -> None:
    for path in paths:
        (repo / path).write_text("v2")
    _git(repo, "commit", "-q", "-am", "change")


def test_the_command_fails_a_branch_that_changes_only_baselines(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _commit(repo, BASELINE)

    assert check_baselines.main(["main", "--repo", str(repo)]) == 1
    assert BASELINE in capsys.readouterr().out


def test_the_command_passes_a_branch_that_changes_a_token_too(repo: Path) -> None:
    _commit(repo, BASELINE, "src/mycoach/email/design_tokens.py")

    assert check_baselines.main(["main", "--repo", str(repo)]) == 0


def test_the_command_compares_with_the_merge_base_not_the_base_tip(repo: Path) -> None:
    """A token change merged into the base after the branch forked doesn't excuse
    the branch's own baseline-only change."""
    _commit(repo, BASELINE)
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "src/mycoach/email/design_tokens.py")
    _git(repo, "checkout", "-q", "pr")

    assert check_baselines.main(["main", "--repo", str(repo)]) == 1
