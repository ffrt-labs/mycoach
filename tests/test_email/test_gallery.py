"""The component gallery (#308): one page showing every email component, rendered by
the real macros and partials from fixture data, so the visual reference can't drift
from the code. The visual suite (``e2e/visual/``) screenshots it light and dark."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from mycoach.email import compat, gallery

TEMPLATES = Path(gallery.__file__).resolve().parent / "templates"

# Macros that write no component of their own: an attribute helper.
NOT_A_COMPONENT = {"section_name"}


def _components() -> set[str]:
    """Every public macro in components/ (``notice.notice``) and every partial
    (``_steps_block.html`` → ``steps_block``), read from the template files."""
    names = set()
    for path in sorted((TEMPLATES / "components").glob("*.html")):
        for macro in re.findall(r"\{%-?\s*macro\s+(\w+)\(", path.read_text()):
            if not macro.startswith("_") and macro not in NOT_A_COMPONENT:
                names.add(f"{path.stem.lstrip('_')}.{macro}")
    for path in sorted(TEMPLATES.glob("_*.html")):
        names.add(path.stem.lstrip("_"))
    return names


class _Entries(HTMLParser):
    """Each ``data-component`` entry's text, and whether it was marked empty."""

    def __init__(self) -> None:
        super().__init__()
        self.entries: dict[str, list[str]] = {}
        self.empty: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if name := a.get("data-component"):
            self.entries.setdefault(name, [])
            if "data-empty" in a:
                self.empty.append(name)


@pytest.fixture(scope="module")
def html() -> str:
    return gallery.render_gallery()


def test_the_gallery_has_an_entry_for_every_component(html: str) -> None:
    parser = _Entries()
    parser.feed(html)

    assert _components() - set(parser.entries) == set()
    assert len(_components()) > 30, "the component scan found the components"


def test_no_component_renders_empty(html: str) -> None:
    """A component handed data it can't show renders nothing: its entry says so."""
    parser = _Entries()
    parser.feed(html)

    assert parser.empty == []


def test_the_gallery_has_the_emails_dark_mode(html: str) -> None:
    assert "@media (prefers-color-scheme: dark)" in html
    assert '<meta name="color-scheme" content="light dark">' in html


def test_the_gallery_renders_the_same_every_time(html: str) -> None:
    assert gallery.render_gallery() == html


def test_the_gallery_uses_only_css_the_mainstream_clients_support(html: str) -> None:
    assert compat.lint(html) == []
