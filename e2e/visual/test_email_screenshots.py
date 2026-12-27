"""Email visual regressions (#308): every email fixture and the component gallery,
screenshotted at desktop and phone width, light and dark, against committed baselines.

    make e2e                  # compare with e2e/visual/baselines/
    make e2e-update-baselines # re-record them after a template, component or token change

A failing screenshot leaves ``<shot>-before.png`` (the baseline), ``-after.png`` (this
render) and ``-diff.png`` (the changed pixels in red) in ``e2e/visual/artifacts/``
(or ``$MYCOACH_VISUAL_ARTIFACTS``); CI uploads them. ``compare.py`` holds the
threshold, ``browser.py`` what keeps a render the same on every Linux machine.
CI's baseline rule (``mycoach.tools.check_baselines``) refuses a branch that changes
baselines without a change to what they show.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from e2e.visual.browser import BROWSER_FILE, HERE, SCHEMES, WIDTHS, Browser
from e2e.visual.compare import compare
from mycoach.email.fixtures import FIXTURES
from mycoach.email.gallery import render_gallery

BASELINES = HERE / "baselines"
ARTIFACTS = Path(os.environ.get("MYCOACH_VISUAL_ARTIFACTS", HERE / "artifacts"))
UPDATE = os.environ.get("MYCOACH_UPDATE_BASELINES") == "1"

PAGES = {f.name: f.render().html for f in FIXTURES} | {"gallery": render_gallery()}
SHOTS = [f"{page}-{view}-{scheme}" for page in PAGES for view in WIDTHS for scheme in SCHEMES]


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    try:
        b = Browser()
    except Exception as e:  # noqa: BLE001 — the e2e suite needs its browser: fail, never skip
        pytest.fail(
            f"No Chromium for Playwright ({e}). Run `uv run playwright install --only-shell "
            "chromium` once."
        )
    yield b
    b.close()


def test_the_browser_is_the_one_the_baselines_were_taken_with(browser: Browser) -> None:
    """Another Chromium build antialiases differently: bump playwright in uv.lock and
    re-record the baselines together."""
    if UPDATE:
        BROWSER_FILE.write_text(browser.version + "\n")
    assert browser.version == BROWSER_FILE.read_text().strip()


@pytest.mark.parametrize("shot", SHOTS)
def test_the_screenshot_matches_its_baseline(browser: Browser, shot: str) -> None:
    page, view, scheme = shot.rsplit("-", 2)
    render = browser.render(PAGES[page], WIDTHS[view], scheme)

    assert render.blocked == [], "an email asked for something off the machine"
    assert render.page_width == WIDTHS[view], "the email is wider than the screen (#312)"
    assert render.untokenised == [], "text with no font from design_tokens.FONTS (#313)"
    assert render.system_fonts == set(), "text drawn in a machine's own font varies by machine"
    baseline = BASELINES / f"{shot}.png"
    if UPDATE:
        BASELINES.mkdir(exist_ok=True)
        baseline.write_bytes(render.png)
    if not baseline.exists():
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        (ARTIFACTS / f"{shot}-after.png").write_bytes(render.png)
        pytest.fail(f"No baseline {baseline.name}: run `make e2e-update-baselines`.")
    result = compare(baseline.read_bytes(), render.png, ARTIFACTS, shot)
    assert result.matches, (
        f"{shot}: {result.reason}. See {', '.join(str(p) for p in result.artifacts)}. "
        "If the change is intended, run `make e2e-update-baselines` and commit the "
        "baselines with it."
    )


def test_every_baseline_belongs_to_a_screenshot() -> None:
    """A removed fixture's baselines go with it."""
    if UPDATE:
        for stale in set(BASELINES.glob("*.png")) - {BASELINES / f"{s}.png" for s in SHOTS}:
            stale.unlink()
    assert sorted(p.stem for p in BASELINES.glob("*.png")) == sorted(SHOTS)
