"""Check a rendered email against its content contract (#307).

The contract is data, in ``content_contract.toml`` beside this module: per email kind,
its sections top to bottom, the ones each state must carry, and what each section must
show. ``check`` reads the rendered email's sections (the rows the layout macros name
with ``data-section``) and returns every way it breaks the contract, so a test, or an
agent, can tell without looking at the email.
"""

import tomllib
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

__all__ = ["CONTRACT_PATH", "KindContract", "Section", "check", "load", "sections"]

CONTRACT_PATH = Path(__file__).with_name("content_contract.toml")


@dataclass(frozen=True)
class KindContract:
    """One email kind's contract (see the header of ``content_contract.toml``)."""

    kind: str
    sections: tuple[str, ...]
    required: tuple[str, ...]
    show: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    text: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    states: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """State -> the sections it requires on top of ``required``."""

    def required_in(self, state: str) -> tuple[str, ...]:
        """Every section a render in ``state`` must carry, in contract order."""
        wanted = set(self.required) | set(self.states.get(state, ()))
        return tuple(name for name in self.sections if name in wanted)


@cache
def load() -> Mapping[str, KindContract]:
    """Every email kind's contract, by kind (the template stem)."""
    data = tomllib.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    return {
        kind: KindContract(
            kind=kind,
            sections=tuple(spec["sections"]),
            required=tuple(spec.get("required", ())),
            show={name: tuple(paths) for name, paths in spec.get("show", {}).items()},
            text={name: tuple(texts) for name, texts in spec.get("text", {}).items()},
            states={
                state: tuple(s.get("required", ())) for state, s in spec.get("states", {}).items()
            },
        )
        for kind, spec in data.items()
    }


@dataclass(frozen=True)
class Section:
    """One named row of a rendered email: its ``data-section`` name, its visible text
    (entities decoded, whitespace collapsed) and its ``<td>``'s span in the HTML."""

    name: str
    text: str
    span: tuple[int, int]


class _SectionReader(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        self._html = html
        self._line_starts = [0]
        for i, char in enumerate(html):
            if char == "\n":
                self._line_starts.append(i + 1)
        self._depth = 0
        self._open: tuple[str, int, int] | None = None
        """The section being read: name, ``<td>`` depth and start offset."""
        self._text: list[str] = []
        self.found: list[Section] = []

    def _offset(self) -> int:
        line, column = self.getpos()
        return self._line_starts[line - 1] + column

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "td":
            return
        self._depth += 1
        name = dict(attrs).get("data-section")
        if name and self._open is None:
            self._open = (name, self._depth, self._offset())
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag != "td":
            return
        if self._open is not None and self._open[1] == self._depth:
            name, _, start = self._open
            end = self._html.index(">", self._offset()) + 1
            self.found.append(Section(name, " ".join("".join(self._text).split()), (start, end)))
            self._open = None
        self._depth -= 1

    def handle_data(self, data: str) -> None:
        if self._open is not None:
            self._text.append(data)


def sections(html: str) -> list[Section]:
    """The email's named sections, top to bottom."""
    reader = _SectionReader(html)
    reader.feed(html)
    reader.close()
    return reader.found


def _values(value: Any, path: Sequence[str]) -> Iterator[str]:
    """The strings at ``path`` under ``value``: mapping keys, attributes, ``*`` for
    every item of a list. Missing or None values yield nothing."""
    if value is None:
        return
    if not path:
        if isinstance(value, str):
            if value.strip():
                yield value
        elif isinstance(value, int | float):
            yield str(value)
        return
    head, rest = path[0], path[1:]
    if head == "*":
        for item in value:
            yield from _values(item, rest)
    elif isinstance(value, Mapping):
        yield from _values(value.get(head), rest)
    else:
        yield from _values(getattr(value, head, None), rest)


def _normal(text: str) -> str:
    return " ".join(text.split())


def check(kind: str, state: str, html: str, inputs: Mapping[str, Any]) -> list[str]:
    """Every way the ``kind`` email in ``state``, rendered as ``html`` from ``inputs``
    (its ``render_<kind>`` arguments), breaks its contract; empty when it meets it."""
    contract = load()[kind]
    label = f"{kind}--{state}"
    found = sections(html)
    violations: list[str] = []

    known = [s for s in found if s.name in contract.sections]
    violations += [
        f"{label}: section {s.name!r} is not in the contract"
        for s in found
        if s.name not in contract.sections
    ]

    # Order: each run of one name must come after every earlier name in the contract.
    runs = [s.name for i, s in enumerate(known) if i == 0 or known[i - 1].name != s.name]
    seen: list[str] = []
    for name in runs:
        later = [s for s in seen if contract.sections.index(s) > contract.sections.index(name)]
        if later:
            violations.append(f"{label}: section {name!r} comes after {later[0]!r}")
        elif name in seen:
            violations.append(f"{label}: section {name!r} is split in two")
        seen.append(name)

    present = {s.name for s in known}
    violations += [
        f"{label}: required section {name!r} is missing"
        for name in contract.required_in(state)
        if name not in present
    ]

    text_of = {
        name: " ".join(s.text for s in known if s.name == name) for name in contract.sections
    }
    for name, paths in contract.show.items():
        for path in paths:
            for value in _values(inputs, path.split(".")):
                if _normal(value) not in text_of[name]:
                    violations.append(f"{label}: section {name!r} does not show {path} ({value!r})")
    for name, texts in contract.text.items():
        violations += [
            f"{label}: section {name!r} does not contain {wanted!r}"
            for wanted in texts
            if _normal(wanted) not in text_of[name]
        ]
    return violations
