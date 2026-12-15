"""The email-client compatibility lint (#307): CSS the mainstream email clients don't
support fails, offline, from the vendored caniemail data."""

import shutil
import subprocess
from pathlib import Path

import pytest

from mycoach.email import compat
from mycoach.email.fixtures import FIXTURES, EmailFixture


def _email(style_block: str = "", style: str = "") -> str:
    return (
        f"<html><head><style>{style_block}</style></head>"
        f'<body><table><tr><td style="{style}">Hi</td></tr></table></body></html>'
    )


@pytest.mark.parametrize("f", FIXTURES, ids=lambda f: f.name)
def test_every_email_uses_only_css_the_mainstream_clients_support(f: EmailFixture) -> None:
    assert compat.lint(f.render().html) == []


def test_well_supported_css_passes() -> None:
    html = _email(
        ".p { font:400 15px/1.6 Arial, sans-serif; color:#333; letter-spacing:.12em; }"
        "@media only screen and (max-width:480px) { .px { padding-left:20px !important; } }",
        style="padding:12px 0;border-top:1px solid #eee;border-radius:8px;width:100%;",
    )

    assert compat.lint(html) == []


def test_an_unsupported_property_in_a_style_attribute_fails() -> None:
    [violation] = compat.lint(_email(style="padding:4px;position:absolute"))

    assert violation.startswith(
        "position (in a style attribute): position is not supported by gmail/desktop-webmail"
    )
    assert "https://www.caniemail.com/features/css-position/" in violation


def test_an_unsupported_function_in_a_style_block_fails() -> None:
    violations = compat.lint(_email(".hero { background-image: linear-gradient(red, blue); }"))

    assert [v.split(": ")[0] for v in violations] == ["linear-gradient() (in .hero)"]


def test_an_unsupported_selector_and_at_rule_fail() -> None:
    violations = compat.lint(
        _email(".cta:hover { color:red; } @supports (display:grid) { .a { color:red; } }")
    )

    assert [v.split(" (in ")[0] for v in violations] == [":hover", "@supports"]


def test_css_variables_fail() -> None:
    violations = compat.lint(_email(style="color:var(--ink)"))

    assert [v.split(": ")[0] for v in violations] == ["var() (in a style attribute)"]


def test_css_the_rule_list_does_not_know_fails_until_someone_decides() -> None:
    [violation] = compat.lint(_email(style="zoom:2"))

    assert violation == (
        "zoom (in a style attribute): not in the compatibility rule list; check it on "
        "caniemail.com and add it to mycoach.email.compat"
    )


def test_vendor_hints_are_ignored() -> None:
    html = _email("body { -webkit-text-size-adjust:100%; -webkit-font-smoothing:antialiased; }")

    assert compat.lint(html) == []


def test_dark_mode_is_a_listed_enhancement_and_other_media_features_are_not() -> None:
    dark = _email("@media (prefers-color-scheme: dark) { .p { color:#fff !important; } }")
    motion = _email("@media (prefers-reduced-motion: reduce) { .p { color:#fff; } }")

    assert compat.lint(dark) == []
    assert [v.split(" (in ")[0] for v in compat.lint(motion)] == ["@media (prefers-reduced-motion)"]


def test_the_rule_list_is_the_vendored_caniemail_data_with_its_source() -> None:
    data = compat.load_support()

    assert data.source_updated
    assert "gmail/desktop-webmail" in data.clients
    assert data.features["css-border-radius"].supported_by_all
    assert not data.features["css-position"].supported_by_all


def test_make_check_runs_the_lint() -> None:
    """The lint is its own target (``make lint-emails``), and ``make check`` runs it once:
    ``make test``'s pytest run collects it, so no extra prerequisite runs it again."""
    if shutil.which("make") is None:
        pytest.fail("make is not installed")
    root = Path(__file__).resolve().parents[2]

    def recipe(target: str) -> str:
        return subprocess.run(
            ["make", "--dry-run", "--always-make", target, "PYTEST_ARGS=", "PYTEST_WORKERS=0"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    assert "pytest -q tests/test_email/test_compat_lint.py" in recipe("lint-emails")
    assert "tests/test_email/test_compat_lint.py" not in recipe("check")

    (test_cmd,) = [line for line in recipe("test").splitlines() if "pytest" in line]
    collected = subprocess.run(
        [*test_cmd.split(), "--collect-only", "-p", "no:cacheprovider"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert collected.returncode == 0, collected.stdout[-2000:] + collected.stderr[-2000:]
    assert "tests/test_email/test_compat_lint.py::test_make_check_runs_the_lint" in (
        collected.stdout
    )
