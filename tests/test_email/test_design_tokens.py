"""The email design tokens (#306): every colour and font an email uses comes from
``email/design_tokens.py``, never typed into a template or component.

A template names a token (``{{ colours.ink.light }}``, ``{{ fonts.sans }}``, or a
chip/zone/border/text/bar map built from the tokens); a raw hex, ``rgb()`` or named
colour, or a font family typed into the template, fails here.
"""

import re
from pathlib import Path

import pytest

from mycoach.email import design_tokens

EMAIL_DIR = Path(design_tokens.__file__).resolve().parent
TEMPLATES = sorted((EMAIL_DIR / "templates").rglob("*.html"))

_COMMENT = re.compile(r"\{#.*?#\}|<!--.*?-->", re.S)
_EXPRESSION = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)
# A hex colour; not an entity (``&#39;``) and not an issue number in prose (#276).
_HEX = re.compile(r"(?<![&\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b")
_COLOUR_FUNCTION = re.compile(r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(", re.I)
# A declaration that sets a colour, and the words its value may hold besides a colour.
_COLOUR_DECLARATION = re.compile(
    r"(?<![-\w])(?:color|background(?:-color)?|border(?:-(?:top|right|bottom|left))?"
    r"(?:-color)?|outline(?:-color)?|fill|stroke)\s*:\s*([^;\"}]*)",
    re.I,
)
_NOT_A_COLOUR = {
    "transparent", "inherit", "initial", "unset", "currentcolor", "none", "important",
    "solid", "dashed", "dotted", "double",
}  # fmt: skip
_FONT_FAMILY = re.compile(
    r"font-family\s*:\s*(?!\{\{)|"
    r"\bfont\s*:[^;'\"]*['\"][A-Za-z]|"
    r"(?<![-\w])(?:sans-serif|serif|monospace|cursive|fantasy|system-ui|ui-monospace|"
    r"ui-sans-serif|ui-serif|-apple-system|BlinkMacSystemFont|Segoe UI|Menlo|Consolas|"
    r"Arial|Helvetica|Georgia|Verdana|Roboto|Inter|IBM Plex(?: \w+)?)(?![-\w])",
    re.I,
)


def raw_values(source: str) -> list[str]:
    """Every raw colour or untokenised font in a template's source.

    Comments are prose (issue numbers, names); a Jinja expression's string literals
    are checked too, since inline styles are built from them.
    """
    source = _COMMENT.sub("", source)
    found = [m.group(0) for m in _HEX.finditer(source)]
    found += [m.group(0) for m in _COLOUR_FUNCTION.finditer(source)]
    found += [m.group(0) for m in _FONT_FAMILY.finditer(source)]
    markup = _EXPRESSION.sub(" ", source)
    for m in _COLOUR_DECLARATION.finditer(markup):
        words = re.findall(r"(?<![-\w#])[a-z]+(?![-\w(])", m.group(1), re.I)
        found += [w for w in words if w.lower() not in _NOT_A_COLOUR]
    return found


@pytest.mark.parametrize(
    "snippet",
    [
        '<td style="color:#c2410c;">',
        '<td style="background:#fff;">',
        "  .x { border:1px solid rgba(251,146,60,.22); }",
        "<div style=\"background:{{ '#10b981' if on else '#d1fae5' }};\">",
        '<td style="color:white;">',
        '<td style="border:1px solid red;">',
        "<td style=\"font:600 14px 'IBM Plex Mono',monospace;\">",
        '<td style="font-family:Georgia;">',
        "{% set cell = \"font:400 14px 'Inter';\" %}",
        "  .x { font:700 15px -apple-system,sans-serif; }",
    ],
)
def test_a_raw_colour_or_font_in_a_template_is_caught(snippet: str) -> None:
    assert raw_values(snippet)


@pytest.mark.parametrize(
    "snippet",
    [
        "{#- Phones (#276): the week strip as a list of days. -#}",
        '<a href="{{ url|default(\'#\', true) }}" class="cta">Open dashboard &rarr;</a>',
        '<td style="color:{{ colours.ink.light }};border:1px solid;">',
        '<td style="font:600 14px {{ fonts.mono }};background:transparent !important;">',
        '<td style="border-top-width:1px;border-top-style:solid;border-radius:6px;">',
        '<span class="msub" style="font-family:{{ fonts.mono }};">',
    ],
)
def test_a_tokenised_template_is_clean(snippet: str) -> None:
    assert raw_values(snippet) == []


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: str(p.relative_to(EMAIL_DIR)))
def test_every_email_template_takes_its_colours_and_fonts_from_the_tokens(path: Path) -> None:
    assert raw_values(path.read_text()) == []


_QUOTED_COLOUR = re.compile(r"[\"'](?:#[0-9a-fA-F]{3,8}|(?:rgba?|hsla?)\([^)]*\))[\"']")


def test_no_email_module_but_the_tokens_types_a_colour() -> None:
    offenders = {
        p.name: found
        for p in sorted(EMAIL_DIR.glob("*.py"))
        if p.name != "design_tokens.py" and (found := _QUOTED_COLOUR.findall(p.read_text()))
    }
    assert offenders == {}


def test_the_font_stylesheet_loads_the_token_families() -> None:
    for family in design_tokens.FONT_FAMILIES:
        assert f"family={family.replace(' ', '+')}:" in design_tokens.FONT_STYLESHEET
