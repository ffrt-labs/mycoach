"""The email component gallery (#308): every component on one page, rendered by the real
macros and partials, so the visual reference is generated from the code and can't drift.

It replaces the static status-components mockup
(``docs/superpowers/specs/assets/2026-11-19-email-redesign/06-status-components.html``)
as the reference. Each component is fed the view its email would hand it: the
fixtures' template contexts (``mycoach.email.fixtures``), with a Life context added
where no fixture has one, all through the real ``render_<kind>`` view builders.

The page extends ``base.html``, so it carries the emails' style sheet and dark mode.
Every entry is a ``data-component`` row (``notice.notice``, ``steps_block``) naming
its macro or partial; an entry whose component rendered nothing is marked
``data-empty``. ``python -m mycoach.tools.render_emails`` writes it next to the emails
as ``gallery.html``; the visual suite (``e2e/visual/``) screenshots it light and dark.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from typing import Any

from mycoach.coaching.life_context import Episode, LifeContext
from mycoach.email import sender
from mycoach.email.design_tokens import CHIP_STYLES
from mycoach.email.fixtures import fixture
from mycoach.email.tones import Chip
from mycoach.models.life_context import EpisodeKind, Equipment, IllnessSeverity

__all__ = ["render_gallery"]

# The daily briefing fixture's day (Wed 18 Nov), ill since Monday.
_BRIEFING_DAY = date(2026, 11, 18)
_ILL_TODAY = Episode(
    id=1,
    kind=EpisodeKind.ILLNESS,
    started_on=date(2026, 11, 17),
    ended_on=None,
    severity=IllnessSeverity.MILD,
)
_TRIP = Episode(
    id=2,
    kind=EpisodeKind.TRAVEL,
    started_on=date(2026, 11, 4),
    ended_on=date(2026, 11, 6),
    equipment=Equipment.HOTEL_GYM,
    tz_shift_hours=6,
)


def _context(kind: str, state: str = "default", **inputs: Any) -> Mapping[str, Any]:
    """A fixture's template context, with ``inputs`` overriding its own."""
    f = fixture(kind, state)
    return replace(f, inputs={**f.inputs, **inputs}).render().context


def render_gallery() -> str:
    """The gallery page's HTML: the same bytes on every run, from fixtures only."""
    context = {
        "briefing": _context("daily_briefing"),
        "ill_briefing": _context(
            "daily_briefing",
            life=LifeContext(today=_BRIEFING_DAY, episodes=[_ILL_TODAY], ramp_back=None),
        ),
        "asking_briefing": _context("daily_briefing", "vitals_asking"),
        "post_workout": _context("post_workout"),
        "plan": _context("weekly_plan"),
        "recap": _context("weekly_recap", episodes=[_TRIP]),
        "nothing_logged": _context("weekly_recap", "nothing_logged"),
        "unavailable": _context("briefing_unavailable"),
        # One chip in every style of the shared chip map.
        "chips": [Chip(name.replace("_", " ").capitalize(), name) for name in CHIP_STYLES],
    }
    return sender.render_template("gallery.html", context)
