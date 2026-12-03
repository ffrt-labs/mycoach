"""Shared tone, session-status, Session intent and Life context maps for every email (#231).

Tones are the only colours that carry meaning. The LLM (in later prompt versions)
picks a tone *label*; code maps it to a chip here, and ``base.html`` generates the
light and dark CSS for every style from ``CHIP_STYLES``. Templates read these maps
(registered as Jinja globals in ``sender``) and never re-type a label or a colour:
status labels come from ``STATUS_LABEL`` (and ``ACTIVITY_LABEL`` for "Extra"), intent
labels from ``INTENT_LABEL``.

Alert is "act now" (a sick banner, a failed job). It is never a session status:
"not done" is watch.
"""

from dataclasses import dataclass

from mycoach.coaching.life_context import ACTIVITY_LABEL, STATUS_LABEL, DayEffect
from mycoach.models.plan import INTENT_LABEL

DARK_PAGE = "#0b0c0e"
"""A near-black for dark mode: the gap between sleep-stage bands. The email sets no page
background of its own (#276); the client's shows."""


@dataclass(frozen=True)
class Colours:
    bg: str
    fg: str
    border: str


@dataclass(frozen=True)
class ChipStyle:
    light: Colours
    dark: Colours


def _filled(light_bg: str, light_fg: str, dark_bg: str, dark_fg: str) -> ChipStyle:
    return ChipStyle(Colours(light_bg, light_fg, light_bg), Colours(dark_bg, dark_fg, dark_bg))


def _outlined(light_border: str, light_fg: str, dark_border: str, dark_fg: str) -> ChipStyle:
    # White on the light page; in dark mode no fill (#276), so the client's own dark
    # background shows through the outline rather than a box of our page colour.
    return ChipStyle(
        Colours("#ffffff", light_fg, light_border), Colours("transparent", dark_fg, dark_border)
    )


TONES: tuple[str, ...] = ("good", "neutral", "watch", "alert")

CHIP_STYLES: dict[str, ChipStyle] = {
    # The four tones.
    "good": _filled("#ecfdf5", "#047857", "#0f2a22", "#6ee7b7"),
    "neutral": _filled("#f4f4f5", "#52525b", "#232327", "#c9c9cd"),
    "watch": _filled("#fffbeb", "#b45309", "#2d2410", "#fcd34d"),
    "alert": _filled("#fef2f2", "#b91c1c", "#331616", "#fca5a5"),
    # Travel: adapted (travel) and the travelling banner.
    "info": _filled("#eff6ff", "#1d4ed8", "#14213d", "#93c5fd"),
    # Brand orange: the quality intents, "Today's pick", "Recommended".
    "accent": _filled("#ea6d1f", "#ffffff", "#fb923c", "#0a0b0d"),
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

ZONE_STYLES: dict[str, ChipStyle] = {
    "z1": _filled("#bfdbfe", "#1e3a8a", "#1e3a8a", "#bfdbfe"),
    "z2": _filled("#3b82f6", "#ffffff", "#2563eb", "#ffffff"),
    "z3": _filled("#f59e0b", "#451a03", "#fbbf24", "#451a03"),
    "z45": _filled("#b91c1c", "#ffffff", "#ef4444", "#0b0c0e"),
}
"""The heart-rate zone bar's bands (Z4 and Z5 share one); ``base.html`` makes them
``.zone-<name>`` classes, light and dark."""


@dataclass(frozen=True)
class Shade:
    """One colour, light and dark."""

    light: str
    dark: str


BORDER_STYLES: dict[str, Shade] = {
    # A table's header rule, a boxed note, a tile or a rest day on the week strip.
    "rule": Shade("#e7e5e4", "rgba(255,255,255,.10)"),
    # The rule between a table's rows.
    "row": Shade("#f4f4f5", "rgba(255,255,255,.06)"),
    # The page-coloured gap between the sleep-stage bands.
    "stage-gap": Shade("#ffffff", DARK_PAGE),
}
"""Border colours (#252); ``base.html`` makes them ``.bd-<name>`` classes, light and
dark. A template types the light colour inline from here (clients that drop the style
sheet keep it) and adds the class, so dark mode can mute it."""

TEXT_STYLES: dict[str, Shade] = {
    # Body text where a cell's class is muted: a block's phase on its block table.
    "body": Shade("#3f3f46", "#c9c9cd"),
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


@dataclass(frozen=True)
class Chip:
    """A label and the ``CHIP_STYLES`` entry it renders in."""

    label: str
    style: str

    @property
    def css(self) -> str:
        return f"chip c-{self.style}"


def tone_chip(tone: str, label: str) -> Chip:
    """A chip in an LLM-picked tone; an unknown tone renders neutral."""
    return Chip(label, tone if tone in TONES else "neutral")


def mark_chip(label: str) -> Chip:
    """The IF or +1 mark on a Guardrail or the week addition (#252)."""
    return Chip(label, "mark")


def _heading(label: str) -> str:
    return label[0].upper() + label[1:]


_STATUS_STYLE: dict[str, str] = {
    "done": "good",
    "substituted": "good",
    "adapted_travel": "info",
    "excused_ill": "neutral",
    "excused_travel": "neutral",
    "not_done_travelling": "neutral-outline",
    "not_done": "watch",
}

_ACTIVITY_STYLE: dict[str, str] = {
    "extra": "muted-outline",
}

SESSION_STATUS_CHIP: dict[str, Chip] = {
    **{
        status: Chip(_heading(STATUS_LABEL[status]), style)
        for status, style in _STATUS_STYLE.items()
    },
    # An Extra activity is not a session status; it is listed apart and never counted.
    **{
        kind: Chip(_heading(ACTIVITY_LABEL[kind]), style) for kind, style in _ACTIVITY_STYLE.items()
    },
}
"""Session status (or Extra activity) → chip, with the glossary label from
``STATUS_LABEL`` (or ``ACTIVITY_LABEL``)."""

QUALITY_INTENTS: frozenset[str] = frozenset({"threshold", "intervals"})
"""The quality intents: solid orange chip, and their day is outlined on the week strip."""

INTENT_CHIP: dict[str, Chip] = {
    intent: Chip(label, "accent" if intent in QUALITY_INTENTS else f"intent-{intent}")
    for intent, label in INTENT_LABEL.items()
}


def intent_chip(intent: str | None) -> Chip | None:
    """The Session intent's chip, or None: no intent (or an unknown one) has no chip."""
    return INTENT_CHIP.get(intent) if intent else None


LIFE_CONTEXT_STYLE: dict[str, str] = {
    DayEffect.SICK: "alert",
    DayEffect.MILD: "watch",
    DayEffect.TRAVEL: "info",
    DayEffect.TRAVEL_NO_TRAINING: "neutral",
    "ramp_back": "good",
}
"""Life context state (the day's ``DayEffect``, or a ramp-back day) → banner/chip style."""

JINJA_GLOBALS = {
    "chip_styles": CHIP_STYLES,
    "tones": TONES,
    "zone_styles": ZONE_STYLES,
    "border_styles": BORDER_STYLES,
    "text_styles": TEXT_STYLES,
    "bar_styles": BAR_STYLES,
    "session_status_chip": SESSION_STATUS_CHIP,
    "intent_chip": intent_chip,
    "tone_chip": tone_chip,
    "mark_chip": mark_chip,
    "life_context_style": LIFE_CONTEXT_STYLE,
    "quality_intents": QUALITY_INTENTS,
}
"""What every email template can read."""
