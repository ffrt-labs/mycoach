"""Code-built views of the Vitals check (#319), for the briefing email and the dashboard.

The question, its possible causes and every number are written here, never by the coach.
One block holds the HRV and resting HR lines too, so no reading is shown twice.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from mycoach.coaching.hrv import format_ms
from mycoach.coaching.vitals import BREATHING_MIN_RISE, OFF_SDS, Baseline, Vital
from mycoach.coaching.vitals_check import PossibleCause, VitalsCheck
from mycoach.config import Settings
from mycoach.email.life_views import Banner
from mycoach.email.links import prefill_url

VITAL_LABEL: Mapping[Vital, str] = {
    Vital.RESTING_HR: "resting HR",
    Vital.HRV: "HRV",
    Vital.BREATHING: "breathing rate",
}
CAUSE_TEXT: Mapping[PossibleCause, str] = {
    PossibleCause.TRAVEL: "your trip",
    PossibleCause.HARD_SESSION: "yesterday's hard session",
}
UNEXPLAINED = "Alcohol, a late meal or a hot room can do this too."

Segment = Mapping[str, str | None]
"""``{"text", "tone"}``, joined by " · " in a line."""


@dataclass(frozen=True)
class VitalsView:
    summary: str | None
    """ "Vitals: all in your usual range"; None without a check for today, or when the
    question already says it."""
    lines: list[Sequence[Segment]] = field(default_factory=list)
    question: Banner | None = None
    """Set on the mornings it asks: the block then tops the email."""
    log_url: str | None = None


def _names(labels: Sequence[str]) -> str:
    text = labels[0] if len(labels) == 1 else f"{', '.join(labels[:-1])} and {labels[-1]}"
    return text[0].upper() + text[1:]


def _unread(check: VitalsCheck) -> list[str]:
    """Each vital that couldn't be judged, and why: no reading, or no baseline yet."""
    n = check.night
    has_reading = {
        Vital.RESTING_HR: n.resting_hr is not None,
        Vital.HRV: n.hrv_ms is not None,
        Vital.BREATHING: n.breathing is not None,
    }
    return [
        f"{VITAL_LABEL[v]}: {'building baseline' if has_reading[v] else 'no reading'}"
        for v in Vital
        if check.assessment.off[v] is None
    ]


def _summary(check: VitalsCheck) -> str:
    unread, off = _unread(check), check.assessment.vitals_off
    read = len(Vital) - len(unread)
    if not off and not unread:
        return "Vitals: all in your usual range"
    parts = []
    if unread:
        parts.append(f"{read} of {len(Vital)} vitals read")
    if off:
        parts.append(f"{_names([VITAL_LABEL[v] for v in off])} outside your usual range")
    elif read:
        parts.append("none outside your usual range")
    if check.ramping_back and check.assessment.has_signal:
        parts.append("recovery may not be complete")
    return " · ".join([*(parts if unread else [f"Vitals: {parts[0]}", *parts[1:]]), *unread])


def usual_range(baseline: Baseline) -> str:
    """ "11–15": the baseline mean, give or take the rise that counts as off."""
    margin = max(OFF_SDS * baseline.sd, BREATHING_MIN_RISE)
    return f"{baseline.mean - margin:.1f}–{baseline.mean + margin:.1f}"


def _breathing_line(check: VitalsCheck) -> list[Segment] | None:
    """Only when it is off: a usual breathing rate gets no line of its own."""
    baseline = check.assessment.breathing_baseline
    if not check.assessment.off[Vital.BREATHING] or baseline is None:
        return None
    text = f"Breathing {check.night.breathing:g} a minute asleep, usual {usual_range(baseline)}"
    return [{"text": text, "tone": "alert"}]


def question_banner(check: VitalsCheck | None) -> Banner | None:
    """ "Feeling ill?", with what was off and what else could explain it; None when the
    check doesn't ask."""
    if check is None or not check.asks:
        return None
    names = _names([VITAL_LABEL[v] for v in check.assessment.vitals_off])
    causes = [CAUSE_TEXT[c] for c in check.causes]
    also = f"{_names(causes)} could explain it too." if causes else UNEXPLAINED
    return Banner(
        style="watch",
        kicker="Vitals check",
        title="Feeling ill?",
        body=f"{names} were outside your usual range last night. {also}",
        link_label="Log an illness →",
    )


def log_illness_url(settings: Settings, check: VitalsCheck) -> str:
    """The illness form with today as its first day, and no last day: still ill."""
    return prefill_url(settings, "illness", check.night.day, None)


def vitals_view(
    check: VitalsCheck | None,
    settings: Settings,
    *,
    hrv_line: str | None = None,
    rhr_line: Sequence[Segment] | None = None,
) -> VitalsView | None:
    """The block, or None with nothing to show. Without a check (unread, or no snapshot)
    it still carries the HRV and resting HR lines."""
    lines: list[Sequence[Segment]] = []
    if hrv_line:
        hrv: list[Segment] = [{"text": hrv_line, "tone": None}]
        if check is not None and check.assessment.off[Vital.HRV]:
            low = format_ms(check.night.hrv_low_upper)
            hrv.append({"text": f"below your low threshold of {low} ms", "tone": "alert"})
        lines.append(hrv)
    if rhr_line:
        lines.append(rhr_line)
    if check is None:
        return VitalsView(None, lines) if lines else None
    if (breathing := _breathing_line(check)) is not None:
        lines.append(breathing)
    question = question_banner(check)
    # The question already names what is off; the summary then only adds what wasn't read.
    return VitalsView(
        summary=None if question is not None and not _unread(check) else _summary(check),
        lines=lines,
        question=question,
        log_url=log_illness_url(settings, check),
    )
