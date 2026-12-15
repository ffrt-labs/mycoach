"""The email design system's tokens (#306): every colour, font, spacing step and radius
an email uses, light and dark, in one place.

The values come from the redesign foundations (spec 2026-11-19-email-redesign); where
the shipped emails differ (dark mode, #266; the phone layout, #276) the shipped value
is the token. Templates read these as Jinja globals (registered through
``tones.JINJA_GLOBALS``) and never type a colour or a font family themselves:
``tests/test_email/test_design_tokens.py`` fails on one.

What a colour *means* (a tone, a session status, an intent) is ``tones``'s business;
this module only says what each named colour is.
"""

from dataclasses import dataclass

from markupsafe import Markup


@dataclass(frozen=True)
class Shade:
    """One colour, light and dark."""

    light: str
    dark: str


@dataclass(frozen=True)
class Colours:
    bg: str
    fg: str
    border: str


@dataclass(frozen=True)
class ChipStyle:
    light: Colours
    dark: Colours


# --- Colours -------------------------------------------------------------------------

COLOURS: dict[str, Shade] = {
    # Headings, the verdict, values, the brand name: the darkest text.
    "ink": Shade("#18191b", "#fafafa"),
    # Body text: the lead sentence, paragraphs, list items, metric labels.
    "body": Shade("#3f3f46", "#c9c9cd"),
    # Section labels, sub-lines, units, the header's date, the footer.
    "muted": Shade("#71717a", "#8b8b93"),
    # A quieter value: VO2max weeks, the rest of the recap's Completion line.
    "secondary": Shade("#52525b", "#a1a1aa"),
    # Brand orange: the logo dot, the CTA, today's steps bar, a quality day's outline.
    "brand": Shade("#ea6d1f", "#fb923c"),
    # Orange text (4.5:1 on white): links, the coach card's kicker, list markers.
    "brand_text": Shade("#c2410c", "#fb923c"),
    # Text on a brand-orange fill.
    "on_brand": Shade("#ffffff", "#0a0b0d"),
    # A box's own fill: an option card. No fill in dark mode (#276).
    "card": Shade("#ffffff", "transparent"),
    # The coach card (and an option card's border).
    "coach_bg": Shade("#fff7ed", "rgba(251,146,60,.09)"),
    "coach_border": Shade("#fed7aa", "rgba(251,146,60,.22)"),
    "coach_text": Shade("#7c2d12", "#e4c9ac"),
    # A day's bar on the steps strip, other than today's.
    "steps_bar": Shade("#a1a1aa", "#57575c"),
    # The ramp-back progress segments on the Life context banner: done, to come.
    "ramp_on": Shade("#10b981", "#34d399"),
    "ramp_off": Shade("#d1fae5", "rgba(52,211,153,.18)"),
    # Last night's sleep stages.
    "sleep_deep": Shade("#1d4ed8", "#3b82f6"),
    "sleep_rem": Shade("#60a5fa", "#60a5fa"),
    "sleep_light": Shade("#bfdbfe", "#1e3a8a"),
}
"""Named colours, light and dark. ``base.html`` sets the light one on a class and the
dark one in its ``prefers-color-scheme: dark`` block."""


def _filled(light_bg: str, light_fg: str, dark_bg: str, dark_fg: str) -> ChipStyle:
    return ChipStyle(Colours(light_bg, light_fg, light_bg), Colours(dark_bg, dark_fg, dark_bg))


def _outlined(light_border: str, light_fg: str, dark_border: str, dark_fg: str) -> ChipStyle:
    # White on the light page; in dark mode no fill (#276), so the client's own dark
    # background shows through the outline rather than a box of our page colour.
    return ChipStyle(
        Colours(COLOURS["card"].light, light_fg, light_border),
        Colours(COLOURS["card"].dark, dark_fg, dark_border),
    )


CHIP_STYLES: dict[str, ChipStyle] = {
    # The four tones.
    "good": _filled("#ecfdf5", "#047857", "#0f2a22", "#6ee7b7"),
    "neutral": _filled("#f4f4f5", "#52525b", "#232327", "#c9c9cd"),
    "watch": _filled("#fffbeb", "#b45309", "#2d2410", "#fcd34d"),
    "alert": _filled("#fef2f2", "#b91c1c", "#331616", "#fca5a5"),
    # Travel: adapted (travel) and the travelling banner.
    "info": _filled("#eff6ff", "#1d4ed8", "#14213d", "#93c5fd"),
    # Brand orange: the quality intents, "Today's pick", "Recommended".
    "accent": _filled(
        COLOURS["brand"].light,
        COLOURS["on_brand"].light,
        COLOURS["brand"].dark,
        COLOURS["on_brand"].dark,
    ),
    # Soft orange: a strength-type sport on the weekly plan, a drop in daily steps.
    "warm": _filled("#fff7ed", "#c2410c", "#2a1d14", "#fdba74"),
    # The IF and +1 marks on a Guardrail or the week addition (#252).
    "mark": _filled("#18191b", "#ffffff", "#3f3f46", "#fafafa"),
    "neutral-outline": _outlined("#d4d4d8", "#52525b", "#3f3f46", "#c9c9cd"),
    "muted-outline": _outlined("#e4e4e7", "#71717a", "#3f3f46", "#a1a1aa"),
    # Session intents other than the quality ones.
    "intent-strength": _outlined("#fed7aa", "#9a3412", "#7c2d12", "#fdba74"),
    "intent-aerobic_base": _outlined("#bfdbfe", "#1d4ed8", "#1e3a8a", "#93c5fd"),
    "intent-recovery": _outlined("#a7f3d0", "#047857", "#065f46", "#6ee7b7"),
    "intent-skill": _outlined("#ddd6fe", "#6d28d9", "#4c1d95", "#c4b5fd"),
}
"""Chip colours: the tones and the other chip styles. ``base.html`` makes them
``.c-<name>`` classes, light and dark; ``tones`` maps meanings onto them."""

ZONE_STYLES: dict[str, ChipStyle] = {
    "z1": _filled("#bfdbfe", "#1e3a8a", "#1e3a8a", "#bfdbfe"),
    "z2": _filled("#3b82f6", "#ffffff", "#2563eb", "#ffffff"),
    "z3": _filled("#f59e0b", "#451a03", "#fbbf24", "#451a03"),
    "z45": _filled("#b91c1c", "#ffffff", "#ef4444", "#0b0c0e"),
}
"""The heart-rate zone bar's bands (Z4 and Z5 share one); ``base.html`` makes them
``.zone-<name>`` classes, light and dark."""

BORDER_STYLES: dict[str, Shade] = {
    # A table's header rule, a boxed note, a tile or a rest day on the week strip.
    "rule": Shade("#e7e5e4", "rgba(255,255,255,.10)"),
    # The rule between a table's rows.
    "row": Shade("#f4f4f5", "rgba(255,255,255,.06)"),
}
"""Border colours (#252); ``base.html`` makes them ``.bd-<name>`` classes, light and
dark. A template types the light colour inline from here (clients that drop the style
sheet keep it) and adds the class, so dark mode can mute it."""

TEXT_STYLES: dict[str, Shade] = {
    # Body text where a cell's class is muted: a block's phase on its block table.
    "body": COLOURS["body"],
    # The warm chip's text: a routine-error set count on the exercise table.
    "warm": Shade(CHIP_STYLES["warm"].light.fg, CHIP_STYLES["warm"].dark.fg),
}
"""Text colours a template types inline (#252); ``base.html`` makes them ``.tx-<name>``
classes, light and dark, after the type classes so they win."""

BAR_STYLES: dict[str, Shade] = {
    # A bar's empty track: the rule between a table's rows (#253).
    "track": BORDER_STYLES["row"],
    # The target range drawn behind its value: the recovery intent's mint border,
    # and in dark mode the in-range green, #34d399, at 22%.
    "band": Shade(CHIP_STYLES["intent-recovery"].light.border, "rgba(52,211,153,.22)"),
    # The value: green inside the target range, amber outside it.
    "in-range": Shade("#10b981", "#34d399"),
    "out-range": Shade("#f59e0b", "#fbbf24"),
}
"""Bar colours (#253); ``base.html`` makes them ``.bar-<name>`` background classes,
light and dark. A template types the light colour inline from here and adds the
class, so dark mode can recolour it."""


# --- Typography ----------------------------------------------------------------------

FONT_FAMILIES: tuple[str, ...] = ("IBM Plex Sans", "IBM Plex Mono")
"""The two web fonts every email loads."""

FONT_STYLESHEET = Markup(
    "https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600"
    "&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap"
)
"""Where ``base.html`` loads ``FONT_FAMILIES`` from, with the weights the emails use."""

FONTS: dict[str, Markup] = {
    # Text: labels, paragraphs, chips, buttons.
    "sans": Markup("'IBM Plex Sans',sans-serif"),
    # The verdict, with the Apple system font as its fallback.
    "sans_display": Markup("'IBM Plex Sans',-apple-system,sans-serif"),
    # The brand name, with the full system-font fallback.
    "sans_brand": Markup("'IBM Plex Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif"),
    # Small figures: set counts, minutes, day abbreviations.
    "mono": Markup("'IBM Plex Mono',monospace"),
    # Large figures (a tile's value, the recap's Completion line) and the header's
    # date, with the system monospace fallbacks.
    "mono_figures": Markup("'IBM Plex Mono',ui-monospace,Menlo,monospace"),
}
"""Font stacks, for a ``font`` shorthand (``font:600 14px {{ fonts.mono }}``). Markup:
the quotes must reach the style sheet as they are, not as HTML entities."""


# --- Spacing and radii (px) ----------------------------------------------------------

SPACE: dict[str, int] = {
    # The email's side padding, and on a phone (≤ 480 px).
    "side": 40,
    "side_phone": 20,
    # Above and below a section; the hero's bottom when it holds none of its blocks.
    "section": 32,
    "hero_bottom": 24,
    # From a section label to its content (12 when the content is a table header).
    "label_gap": 16,
    # Between list and table rows, and between tiles.
    "row_gap": 12,
    "tile_gap": 8,
}
"""The layout's spacing scale (spec: Layout system)."""

RADII: dict[str, int] = {
    "card": 12,  # the coach card, the Life context banner
    "box": 10,  # the CTA, an option card, a notice box
    "bar": 6,  # the zone bar and other bars
    "mark": 4,  # the IF / +1 mark
    "dot": 3,  # the logo dot, a steps bar's top
    "pill": 999,  # a chip
}
"""Corner radii."""


JINJA_GLOBALS = {
    "colours": COLOURS,
    "chip_styles": CHIP_STYLES,
    "zone_styles": ZONE_STYLES,
    "border_styles": BORDER_STYLES,
    "text_styles": TEXT_STYLES,
    "bar_styles": BAR_STYLES,
    "fonts": FONTS,
    "font_stylesheet": FONT_STYLESHEET,
    "space": SPACE,
    "radii": RADII,
}
"""The tokens, as every email template reads them."""
