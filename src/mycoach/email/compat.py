"""The email-client compatibility lint (#307): CSS the mainstream clients don't support.

``lint(html)`` reads every ``<style>`` block and ``style`` attribute of a rendered email,
names the caniemail feature behind each property, value, at-rule and selector, and
fails any feature that a mainstream client does not support at all (``n``). Partial
support (``a``) passes: caniemail's partial notes are about edge cases the emails don't
use.

The support data is vendored: ``caniemail_css.toml``, generated from
https://www.caniemail.com/api/data.json by ``scripts/vendor_caniemail.py`` (caniemail is
MIT-licensed, https://github.com/hteumeuleu/caniemail). The lint never calls the
network, so it gives the same answer on every run until that file is regenerated. The
clients are the ones listed there; classic Outlook for Windows is not one of them (see
the script).

Two lists here record the decisions the data can't make: ``ENHANCEMENTS`` (features a
client lacks that an email uses on purpose, because it degrades to something correct)
and ``UNTRACKED`` (CSS caniemail doesn't track, with why it is safe). Anything the lint
can't place fails, so new CSS is a decision, never a silent pass.
"""

import re
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import cache
from html.parser import HTMLParser
from pathlib import Path

__all__ = ["ENHANCEMENTS", "SUPPORT_PATH", "UNTRACKED", "Feature", "Support", "lint"]

SUPPORT_PATH = Path(__file__).with_name("caniemail_css.toml")

ENHANCEMENTS: Mapping[str, str] = {
    "css-at-media-prefers-color-scheme": (
        "Dark mode (#266). Gmail ignores it and shows the light design, which is complete "
        "on its own."
    ),
    "css-color-scheme": (
        "A hint beside the color-scheme meta tags; a client that ignores it shows the light design."
    ),
    "css-height": (
        "Yahoo renders height as min-height (caniemail's note). Every height here sizes "
        "an empty or one-line box (a dot, a bar, a tick row), so it comes out the same."
    ),
    "css-border-spacing": (
        "Outlook for Mac ignores it: the tiles and zone bands lose their 2 px gaps and "
        "touch. Every value stays readable."
    ),
    "css-table-layout": (
        "Outlook for Mac ignores table-layout:fixed: columns size to their content "
        "instead of sharing the row equally. The tables still fit the 600 px email."
    ),
}
"""caniemail feature -> why an email may use it although a mainstream client doesn't,
and what that client shows instead."""

UNTRACKED: Mapping[str, str] = {
    "color": "CSS1 text colour: every client supports it.",
    "font-family": "CSS1: every client supports it, falling back along the stack.",
    "font-style": "CSS1: every client supports it.",
    "supported-color-schemes": "Apple Mail's older name for color-scheme; a hint.",
    ":root": "Its rule holds only color-scheme hints; a client that drops it loses nothing.",
}
"""CSS caniemail doesn't track -> why it is safe in an email."""

_VENDOR_PREFIX = re.compile(r"^(-[a-z]+-|mso-)")
"""Vendor-prefixed and Outlook (``mso-``) properties: a client that doesn't know one
ignores it, so they are hints, never breakage."""

_LONGHANDS: Mapping[str, str] = {
    **{
        f"border{side}{part}": "css-border"
        for side in ("", "-top", "-right", "-bottom", "-left")
        for part in ("", "-width", "-style", "-color")
    },
    **{f"padding-{side}": "css-padding" for side in ("top", "right", "bottom", "left")},
    **{f"margin-{side}": "css-margin" for side in ("top", "right", "bottom", "left")},
    **{side: "css-left-right-top-bottom" for side in ("top", "right", "bottom", "left")},
    **{
        f"border-{corner}-radius": "css-border-radius"
        for corner in ("top-left", "top-right", "bottom-left", "bottom-right")
    },
}
"""Longhand properties caniemail tracks under their shorthand's feature."""

_DISPLAY_VALUES: Mapping[str, str] = {
    "flex": "css-display-flex",
    "inline-flex": "css-display-flex",
    "grid": "css-display-grid",
    "inline-grid": "css-display-grid",
    "none": "css-display-none",
}

_FUNCTIONS: Mapping[str, str] = {
    "calc": "css-unit-calc",
    "var": "css-variables",
    "clamp": "css-function-clamp",
    "min": "css-function-min",
    "max": "css-function-max",
    "light-dark": "css-function-light-dark",
    "linear-gradient": "css-linear-gradient",
    "radial-gradient": "css-radial-gradient",
    "conic-gradient": "css-conic-gradient",
    "rgb": "css-rgb",
    "rgba": "css-rgba",
}

_UNITS: Mapping[str, str] = {
    unit: f"css-unit-{unit}" for unit in ("rem", "vh", "vw", "vmin", "vmax", "ch", "ex")
}

_MEDIA_FEATURES: Mapping[str, str] = {
    "prefers-color-scheme": "css-at-media-prefers-color-scheme",
    "prefers-reduced-motion": "css-at-media-prefers-reduced-motion",
    "hover": "css-at-media-hover",
    "orientation": "css-at-media-orientation",
    "device-pixel-ratio": "css-at-media-device-pixel-ratio",
}
"""Media features caniemail tracks on their own; the rest are plain ``@media``."""

_AT_RULES: Mapping[str, str] = {
    "media": "css-at-media",
    "font-face": "css-at-font-face",
    "import": "css-at-import",
    "keyframes": "css-at-keyframes",
    "supports": "css-at-supports",
}


# --- The vendored data ----------------------------------------------------------------


@dataclass(frozen=True)
class Feature:
    """One caniemail CSS feature: ``support`` is its latest result per client."""

    slug: str
    title: str
    url: str
    tested: str
    support: Mapping[str, str]

    @property
    def unsupported_by(self) -> list[str]:
        """The clients where it does not work at all."""
        return [client for client, result in self.support.items() if result == "n"]

    @property
    def supported_by_all(self) -> bool:
        return not self.unsupported_by


@dataclass(frozen=True)
class Support:
    source_updated: str
    clients: tuple[str, ...]
    features: Mapping[str, Feature]


@cache
def load_support() -> Support:
    """The vendored caniemail data (``caniemail_css.toml``)."""
    data = tomllib.loads(SUPPORT_PATH.read_text(encoding="utf-8"))
    clients = tuple(data["clients"])
    return Support(
        source_updated=data["source_updated"],
        clients=clients,
        features={
            slug: Feature(
                slug=slug,
                title=spec["title"],
                url=spec["url"],
                tested=spec["tested"],
                support=dict(zip(clients, spec["support"], strict=True)),
            )
            for slug, spec in data["features"].items()
        },
    )


# --- Reading the CSS out of the email -------------------------------------------------


class _StyleReader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.attributes: list[str] = []
        self._in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "style":
            self._in_style = True
            self.blocks.append("")
        style = dict(attrs).get("style")
        if style:
            self.attributes.append(style)

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self.blocks[-1] += data


@dataclass(frozen=True)
class _Use:
    """One piece of CSS that maps to a feature: what it is and where it is."""

    what: str
    where: str
    feature: str | None
    """The caniemail slug, ``UNTRACKED``'s key, or None when nothing places it."""


def _declarations(body: str) -> Iterator[tuple[str, str]]:
    for declaration in body.split(";"):
        name, sep, value = declaration.partition(":")
        if sep and name.strip():
            yield name.strip().lower(), value.strip()


def _property_feature(name: str, features: Mapping[str, Feature]) -> str | None:
    if name in UNTRACKED:
        return name
    if name in _LONGHANDS:
        return _LONGHANDS[name]
    slug = f"css-{name}"
    return slug if slug in features else None


def _declaration_uses(
    name: str, value: str, where: str, features: Mapping[str, Feature]
) -> Iterator[_Use]:
    if _VENDOR_PREFIX.match(name):
        return
    yield _Use(name, where, _property_feature(name, features))
    lowered = value.lower()
    if name == "display" and lowered.split()[0:1] and lowered.split()[0] in _DISPLAY_VALUES:
        yield _Use(f"display:{lowered.split()[0]}", where, _DISPLAY_VALUES[lowered.split()[0]])
    for function in re.findall(r"([a-z-]+)\(", lowered):
        if function in _FUNCTIONS:
            yield _Use(f"{function}()", where, _FUNCTIONS[function])
        elif function != "url":
            yield _Use(f"{function}()", where, None)
    for unit in sorted(set(re.findall(r"\d(rem|vh|vw|vmin|vmax|ch|ex)\b", lowered))):
        yield _Use(unit, where, _UNITS[unit])
    if "!important" in lowered.replace(" ", ""):
        yield _Use("!important", where, "css-important")


def _selector_uses(selector: str, features: Mapping[str, Feature]) -> Iterator[_Use]:
    where = " ".join(selector.split())
    for pseudo in re.findall(r"::?[a-z-]+", selector.lower()):
        if pseudo in UNTRACKED:
            continue
        kind = "element" if pseudo.startswith("::") else "class"
        slug = f"css-pseudo-{kind}-{pseudo.lstrip(':')}"
        yield _Use(pseudo, where, slug if slug in features else None)
    for char, slug in (
        ("[", "css-selector-attribute"),
        (">", "css-selector-child"),
        ("+", "css-selector-adjacent-sibling"),
        ("~", "css-selector-general-sibling"),
        ("*", "css-selector-universal"),
    ):
        if char in selector:
            yield _Use(char, where, slug)


def _at_rule_uses(prelude: str) -> Iterator[_Use]:
    where = " ".join(prelude.split())
    name = prelude[1:].split("(")[0].split()[0].lower() if prelude[1:].strip() else ""
    yield _Use(f"@{name}", where, _AT_RULES.get(name))
    if name == "media":
        for feature in re.findall(r"\(\s*([a-z-]+)", prelude.lower()):
            for key, slug in _MEDIA_FEATURES.items():
                if feature.endswith(key):
                    yield _Use(f"@media ({key})", where, slug)


def _block_uses(css: str, features: Mapping[str, Feature]) -> Iterator[_Use]:
    """Every use in a style sheet: at-rule preludes, selectors and declarations, nested
    blocks (``@media``) included."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    stack: list[str] = []
    text = ""
    for char in css:
        if char == "{":
            head = text.strip()
            stack.append(head)
            if head.startswith("@"):
                yield from _at_rule_uses(head)
            else:
                yield from _selector_uses(head, features)
            text = ""
        elif char == "}":
            if stack:
                head = stack.pop()
                if not head.startswith("@"):
                    for name, value in _declarations(text):
                        yield from _declaration_uses(name, value, head, features)
            text = ""
        else:
            text += char


def _uses(html: str, features: Mapping[str, Feature]) -> Iterator[_Use]:
    reader = _StyleReader()
    reader.feed(html)
    reader.close()
    for block in reader.blocks:
        yield from _block_uses(block, features)
    for attribute in reader.attributes:
        for name, value in _declarations(attribute):
            yield from _declaration_uses(name, value, "a style attribute", features)


def lint(html: str) -> list[str]:
    """Every use of CSS in ``html`` that a mainstream client doesn't support, or that the
    rule list can't place, once per feature and place; empty when the email passes."""
    support = load_support()
    violations: list[str] = []
    for use in _uses(html, support.features):
        if use.feature is None:
            message = (
                f"{use.what} (in {use.where}): not in the compatibility rule list; check it "
                "on caniemail.com and add it to mycoach.email.compat"
            )
        elif use.feature in UNTRACKED or use.feature in ENHANCEMENTS:
            continue
        else:
            feature = support.features[use.feature]
            if feature.supported_by_all:
                continue
            message = (
                f"{use.what} (in {use.where}): {feature.title} is not supported by "
                f"{', '.join(feature.unsupported_by)} ({feature.url}, tested {feature.tested})"
            )
        if message not in violations:
            violations.append(message)
    return violations
