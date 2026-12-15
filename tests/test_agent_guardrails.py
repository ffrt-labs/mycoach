"""Agents can't read the athlete's personal data or real credentials (#298).

The checked-in ``.claude/settings.json`` denies Read on every personal-data path. The rules
are relative to the session's working directory, so they cover a session started in the main
checkout, not the main checkout's files seen from a worktree session; those need absolute
paths in the user's own settings. This only checks the rules are present.
"""

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# The personal-data and credential paths named in #295 and #298, as Claude Code deny rules.
REQUIRED_READ_DENIES = [
    "Read(./.env)",
    "Read(./**/.env)",
    "Read(./**/mycoach.db*)",
    "Read(./**/verify.db-*)",
    "Read(./**/garmin-api-data/**)",
    "Read(./**/*.har)",
    "Read(./**/.garmin_tokens/**)",
]

# Wildcards that would also hide .env.example and the safe-mode env file agents need.
TOO_BROAD_ENV_DENIES = {"Read(./.env*)", "Read(./**/.env*)", "Read(./.env.*)", "Read(./**/.env.*)"}


def _deny_rules() -> list[str]:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    return settings["permissions"]["deny"]


@pytest.mark.parametrize("rule", REQUIRED_READ_DENIES)
def test_checked_in_settings_deny_reading_personal_data(rule: str) -> None:
    assert rule in _deny_rules()


def test_safe_env_files_stay_readable() -> None:
    assert not TOO_BROAD_ENV_DENIES & set(_deny_rules())


def test_readme_python_module_commands_exist() -> None:
    modules = re.findall(r"python -m ([\w.]+)", (ROOT / "README.md").read_text())
    assert "mycoach.tools.migrate" in modules
    for module in modules:
        assert importlib.util.find_spec(module) is not None, module


@pytest.mark.parametrize(
    ("path", "protected"),
    [
        ("e2e/visual/baselines/daily_briefing--default--desktop-light.png", True),
        ("e2e/visual/test_email_screenshots.py", False),
        ("src/mycoach/main.py", False),
    ],
)
def test_harness_protects_the_screenshot_baselines(path: str, protected: bool) -> None:
    """The Stop gate flags a changed baseline: PROTECTED_PATTERN is an extended regex over
    repo-relative paths, read by sourcing .claude/harness.env in bash."""
    script = '. .claude/harness.env; printf "%s\\n" "$1" | grep -Eq "$PROTECTED_PATTERN"'
    result = subprocess.run(["bash", "-c", script, "_", path], cwd=ROOT)
    assert (result.returncode == 0) is protected
