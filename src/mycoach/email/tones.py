"""Shared tone, session-status, Session intent and Life context maps for every email (#231).

Tones are the only colours that carry meaning. The LLM (in later prompt versions)
picks a tone *label*; code maps it to a chip here, and ``base.html`` generates the
light and dark CSS for every style from ``design_tokens.CHIP_STYLES``: the colours
are design tokens (#306), and this module says what they mean. Templates read these
maps (registered as Jinja globals in ``sender``) and never re-type a label or a colour:
status labels come from ``STATUS_LABEL`` (and ``ACTIVITY_LABEL`` for "Extra"), intent
labels from ``INTENT_LABEL``.

Alert is "act now" (a sick banner, a failed job). It is never a session status:
"not done" is watch.
"""

from dataclasses import dataclass

from mycoach.coaching.life_context import ACTIVITY_LABEL, STATUS_LABEL, DayEffect
from mycoach.email import design_tokens
from mycoach.models.plan import INTENT_LABEL

TONES: tuple[str, ...] = ("good", "neutral", "watch", "alert")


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

TRAVEL_CHIP = Chip("Travel", LIFE_CONTEXT_STYLE[DayEffect.TRAVEL])
"""The weekly plan's week strip mark on a day a trip covers."""

JINJA_GLOBALS = {
    **design_tokens.JINJA_GLOBALS,
    "tones": TONES,
    "session_status_chip": SESSION_STATUS_CHIP,
    "intent_chip": intent_chip,
    "tone_chip": tone_chip,
    "mark_chip": mark_chip,
    "life_context_style": LIFE_CONTEXT_STYLE,
    "quality_intents": QUALITY_INTENTS,
}
"""What every email template can read: the design tokens and these maps."""
