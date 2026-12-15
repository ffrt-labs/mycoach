"""The screenshot baseline rule (#308): fail a branch that changes the email screenshot
baselines without changing what they show.

    python -m mycoach.tools.check_baselines BASE [--repo DIR]

Compares the branch with its merge base on ``BASE`` (CI passes the PR's base ref,
``origin/main``). The baselines under ``e2e/visual/baselines/`` may change only in a
branch that also changes something they are rendered from: a template or component
(``src/mycoach/email/templates/``), a token (``email/design_tokens.py``), the fixtures
or view code (the rest of ``src/mycoach/email/``), or the visual suite itself
(``e2e/visual/``: its viewports, fonts or browser settings). A branch that only
re-records baselines would make a failing comparison pass without a reason, so it fails.
Exit 0 when the rule holds, 1 when it is broken, 2 when git can't answer.
"""

import argparse
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

BASELINES = "e2e/visual/baselines/"
"""Where the screenshot baselines live: every file in it, PNG or not."""

SOURCES = ("src/mycoach/email/", "e2e/visual/")
"""What the baselines are rendered from: a change here may change a baseline."""


def violation(changed: Iterable[str]) -> str | None:
    """Why the changed paths (repo-relative, ``/``-separated) break the rule, or None."""
    paths = list(changed)
    baselines = sorted(p for p in paths if p.startswith(BASELINES))
    if not baselines:
        return None
    if any(p.startswith(SOURCES) and not p.startswith(BASELINES) for p in paths):
        return None
    listed = "\n".join(f"  {p}" for p in baselines)
    return (
        "Screenshot baselines changed, but no template, component, token, fixture or "
        f"visual-suite file did:\n{listed}\n"
        "Change the baselines only together with the change that moves them "
        f"(anything under {' or '.join(SOURCES)})."
    )


def changed_paths(base: str, repo: Path) -> list[str]:
    """Paths the branch changed since it forked from ``base`` (added, changed, deleted)."""
    out = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", "--no-renames", f"{base}...HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mycoach.tools.check_baselines")
    parser.add_argument("base", help="the ref the branch merges into, e.g. origin/main")
    parser.add_argument("--repo", type=Path, default=Path("."), help="default: .")
    args = parser.parse_args(argv)
    try:
        paths = changed_paths(args.base, args.repo)
    except subprocess.CalledProcessError as e:
        print(f"git diff against {args.base} failed: {e.stderr.strip()}", file=sys.stderr)
        return 2
    message = violation(paths)
    if message:
        print(message)
        return 1
    print("Baseline rule holds.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
