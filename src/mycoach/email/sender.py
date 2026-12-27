"""Email sender with SMTP and Resend API backends.

Sends coaching emails (daily briefing, weekly plan, post-workout, weekly recap).
Backend is selected based on configuration: Resend API key takes precedence over SMTP.
"""

import logging
import smtplib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, ParamSpec

import resend
from jinja2 import Environment, FileSystemLoader, select_autoescape
from jinja2.utils import Namespace

from mycoach.clock import current_clock
from mycoach.coaching.body import BodySummary
from mycoach.coaching.context import OpenThisWeek
from mycoach.coaching.email_schemas import (
    DailyBriefingEmail,
    PlanNotes,
    PostWorkoutEmail,
    WeeklyRecapEmail,
)
from mycoach.coaching.hrv import format_ms, hrv_band_text, hrv_status_word
from mycoach.coaching.life_context import Episode, LifeContext
from mycoach.coaching.resting_hr import RestingHrSummary
from mycoach.coaching.sleep_regularity import SleepRegularitySummary
from mycoach.coaching.steps import StepsSummary
from mycoach.coaching.strength_minutes import StrengthMinutesSummary
from mycoach.coaching.vitals_check import VitalsCheck
from mycoach.coaching.vo2max import Vo2maxSummary
from mycoach.coaching.week_completion import WeekCompletion
from mycoach.coaching.zone2 import Zone2Summary
from mycoach.config import Settings, get_settings
from mycoach.email.briefing_views import (
    RECOMMENDED_CHIP,
    headline_view,
    last_night_view,
    options_view,
    tonight_view,
)
from mycoach.email.coach_notes import (
    NOTES_UNAVAILABLE,
    block_rows,
    coach_notes,
    ready_chip,
    tip_chip,
)
from mycoach.email.life_views import (
    life_banner,
    life_chip,
    open_week_view,
    week_status,
)
from mycoach.email.links import (
    dashboard_url,
    default_schedule_url,
    insight_url,
    life_context_url,
    log_episode_url,
)
from mycoach.email.outbox import write_to_outbox
from mycoach.email.plan_views import (
    default_schedule_notices,
    life_context_notices,
    notes_unavailable_notices,
    plan_card,
    plan_totals,
    routine_error_notices,
    travel_days,
    week_strip,
)
from mycoach.email.recap_views import (
    completion_hero,
    episode_line,
    extra_rows,
    lift_rows,
    load_rows,
    quick_replies,
    recovery_tiles,
    session_rows,
    setup_notices,
    strength_minutes_line,
)
from mycoach.email.recap_views import (
    session_notes as recap_session_notes,
)
from mycoach.email.tones import JINJA_GLOBALS
from mycoach.email.vitals_views import vitals_view
from mycoach.email.workout_stats import (
    session_intent,
    stat_grid,
    stat_tiles,
    trend_table,
    zone_bar,
)
from mycoach.sport_display import sport_display

logger = logging.getLogger(__name__)

P = ParamSpec("P")

_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
_jinja_env = Environment(
    loader=FileSystemLoader(_TEMPLATE_DIR),
    autoescape=select_autoescape(["html"]),
)
_jinja_env.globals.update(JINJA_GLOBALS)
# A fresh layout state per email: tracks the first section after the hero (#231).
_jinja_env.globals["ui_layout"] = lambda: Namespace(after_hero=True)


class EmailSendError(RuntimeError):
    """A backend was asked to send a message and refused, with its reason.

    Raised instead of returning False so the reason the backend gave survives to
    whoever reads the failure. A scheduled job's ``JobRun.error`` is the only
    durable account of why a run failed; collapsing "Resend says the sender
    domain is unverified" into a bare False forced that reader back into the
    logs to re-derive it. A False return now means only that no backend was
    available to attempt the send at all.
    """


def render_template(template_name: str, context: Mapping[str, Any]) -> str:
    """Render a Jinja2 email template with the given context: an email, or a page
    built from the email components (the gallery, #308)."""
    return _jinja_env.get_template(template_name).render(**context)


_render_template = render_template


@dataclass(frozen=True)
class RenderedEmail:
    """One email, rendered and not sent (#307): what each ``render_<kind>`` returns.

    ``kind`` is the template stem (``daily_briefing``), ``context`` the template
    context the HTML was rendered from, and ``settings`` the settings it was rendered
    with, which its ``send_<kind>`` sends with.
    """

    kind: str
    subject: str
    html: str
    context: Mapping[str, Any] = field(repr=False)
    settings: Settings = field(repr=False, compare=False)


def _rendered(
    kind: str,
    subject: str,
    settings: Settings,
    context: dict[str, Any],
) -> RenderedEmail:
    return RenderedEmail(
        kind=kind,
        subject=subject,
        html=_render_template(f"{kind}.html", context),
        context=context,
        settings=settings,
    )


def _sends(render: Callable[P, RenderedEmail]) -> Callable[P, bool]:
    """``send_<kind>`` from ``render_<kind>``: same arguments, renders then sends.

    The send goes through ``send_email`` (looked up when called, so tests can patch
    it), which returns False when there was no backend to attempt it.
    """

    def send(*args: P.args, **kwargs: P.kwargs) -> bool:
        email = render(*args, **kwargs)
        return send_email(
            email.settings.email_to, email.subject, email.html, email.settings, kind=email.kind
        )

    send.__name__ = send.__qualname__ = render.__name__.replace("render_", "send_", 1)
    send.__doc__ = render.__doc__
    return send


def _send_via_resend(settings: Settings, to: str, subject: str, html: str) -> None:
    """Send email using Resend API.

    Returns only once Resend has accepted the message; raises ``EmailSendError``
    carrying Resend's own words if it refuses.
    """
    resend.api_key = settings.email_resend_api_key
    try:
        resend.Emails.send(
            {
                "from": settings.email_from,
                "to": [to],
                "subject": subject,
                "html": html,
            }
        )
    except Exception as e:
        logger.exception("Resend send failed")
        raise EmailSendError(f"Resend rejected the message: {e}") from e


def _send_via_smtp(settings: Settings, to: str, subject: str, html: str) -> None:
    """Send email using SMTP.

    Returns only once the server has accepted the message; raises
    ``EmailSendError`` carrying its own words if it refuses.
    """
    msg = MIMEMultipart("alternative")
    msg["From"] = settings.email_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(settings.email_smtp_host, settings.email_smtp_port) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            if settings.email_smtp_user:
                server.login(settings.email_smtp_user, settings.email_smtp_password)
            server.sendmail(settings.email_from, to, msg.as_string())
    except Exception as e:
        logger.exception("SMTP send failed")
        raise EmailSendError(
            f"SMTP host {settings.email_smtp_host}:{settings.email_smtp_port} "
            f"rejected the message: {e}"
        ) from e


def send_email(
    to: str,
    subject: str,
    html: str,
    settings: Settings | None = None,
    *,
    kind: str = "email",
) -> bool:
    """Send an email using the configured backend.

    Returns True once a backend has accepted the message, and False when there
    was no backend to attempt it — email switched off, or none configured. A
    backend that attempts the send and refuses raises ``EmailSendError`` so its
    reason is not lost.

    In dev-safe the backend is always the outbox (#302), whatever the email
    settings say: the message is written to ``.outbox/<timestamp>-<kind>.html``
    and Resend and SMTP are never reached. ``kind`` names the email (its template
    stem).
    """
    if settings is None:
        settings = get_settings()

    if settings.dev_safe:
        path = write_to_outbox(kind, subject, html, settings.email_outbox_dir, to=to)
        logger.info("Dev-safe: wrote %s email to %s", kind, path)
        return True

    if not settings.email_enabled:
        logger.debug("Email disabled, skipping send to %s", to)
        return False

    if settings.email_resend_api_key:
        _send_via_resend(settings, to, subject, html)
    elif settings.email_smtp_host:
        _send_via_smtp(settings, to, subject, html)
    else:
        logger.warning("No email backend configured (no Resend API key or SMTP host)")
        return False
    return True


def _format_hrv_line(snapshot: dict | None) -> str | None:  # type: ignore[type-arg]
    """Today's HRV line, rendered from the DB snapshot (#197), or None without HRV data.

    Leads with the 7-day avg against Garmin's baseline band, last night as context:
    ``HRV 52 ms 7-day avg · your range 47–58 · Balanced · last night 48 ms``. Before
    Garmin has a band the range and status give way to "Building baseline".
    """
    if not snapshot:
        return None
    weekly = snapshot.get("hrv_7day_avg")
    last_night = snapshot.get("hrv_last_night_ms")
    if weekly is None and last_night is None:
        return None
    parts = [f"HRV {format_ms(weekly)} ms 7-day avg" if weekly is not None else "HRV"]
    band = hrv_band_text(snapshot)
    if band is not None:
        parts.append(f"your range {band}")
        status = snapshot.get("hrv_status_text")
        if status:
            parts.append(hrv_status_word(status))
    else:
        parts.append("Building baseline")
    if last_night is not None:
        parts.append(f"last night {format_ms(last_night)} ms")
    return " · ".join(parts)


_RHR_TREND_TONE = {"up": "watch", "down": "good", "neutral": None}
"""Lower resting HR is better: the opposite of steps."""


def _resting_hr_line(summary: RestingHrSummary | None) -> list[dict[str, str | None]] | None:
    """The Resting HR line (#201) as ``{"text", "tone"}`` segments joined by " · ", or
    None without a 7-day avg.

    ``Resting HR 54 bpm 7-day avg · +2 vs previous 7 days · today 58 bpm``; an
    elevated today reads ``today 60 bpm, +6 above avg`` in the alert tone.
    """
    if summary is None or summary.avg_7d is None:
        return None
    parts: list[dict[str, str | None]] = [
        {"text": f"Resting HR {summary.avg_7d} bpm 7-day avg", "tone": None}
    ]
    if summary.change is not None and summary.trend is not None:
        parts.append(
            {
                "text": f"{_signed(summary.change, 0)} vs previous 7 days",
                "tone": _RHR_TREND_TONE[summary.trend],
            }
        )
    if summary.today is not None:
        if summary.elevated:
            above = _signed(summary.today - summary.avg_7d, 0)
            parts.append({"text": f"today {summary.today} bpm, {above} above avg", "tone": "alert"})
        else:
            parts.append({"text": f"today {summary.today} bpm", "tone": None})
    return parts


def _signed(value: float, places: int) -> str:
    """``+0.20`` / ``−0.70`` with a real minus sign."""
    return f"{value:+.{places}f}".replace("-", "−")


def _body_view(body: BodySummary | None, settings: Settings) -> dict[str, Any] | None:
    """Display strings for the Body block (_body_block.html); None renders no block.

    A row's ``rest`` is the part of its value that goes on a line of its own on a phone
    (#312); ``sep`` is what joins the two when they share a line."""
    if body is None:
        return None
    rows: list[dict[str, str | None]] = []
    if body.weight is not None:
        w = body.weight
        rows.append(
            {
                "label": "Weight",
                "badge": "stale" if w.stale else None,
                "sub": w.when,
                "value": f"{w.latest_kg:.1f} kg",
            }
        )
        if w.trend_kg is not None and w.rate_kg_per_week is not None:
            rows.append(
                {
                    "label": "Trend",
                    "sub": "28-day rate",
                    "value": f"{w.trend_kg:.1f} kg",
                    "sep": "·",
                    "rest": f"{_signed(w.rate_kg_per_week, 2)} kg/wk",
                }
            )
    if body.waist is not None:
        waist = body.waist
        rows.append({"label": "Waist", "sub": waist.when, "value": f"{waist.latest_cm:.1f} cm"})
        if waist.ratio is not None:
            rows.append(
                {"label": "Waist/height", "sub": "target < 0.50", "value": f"{waist.ratio:.2f}"}
            )
        if waist.change_cm is not None:
            meaningful = waist.change_meaningful
            rows.append(
                {
                    "label": "4-week change",
                    "value": f"{_signed(waist.change_cm, 1)} cm" if meaningful else "no change",
                    "rest": "in 4 weeks" if meaningful else None,
                }
            )
    nudges = []
    if body.weigh_in_due:
        nudges.append("⏰ Time to weigh in")
    if body.waist_check_due:
        nudges.append("📏 Waist check due")
    return {
        "empty": body.empty,
        "rows": rows,
        "nudges": nudges,
        "url": f"{settings.app_base_url}/body",
    }


def render_daily_briefing(
    content: Mapping[str, Any] | DailyBriefingEmail | None,
    settings: Settings | None = None,
    *,
    steps: StepsSummary | None = None,
    hrv: dict | None = None,  # type: ignore[type-arg]
    body: BodySummary | None = None,
    vo2max: Vo2maxSummary | None = None,
    resting_hr: RestingHrSummary | None = None,
    sleep_regularity: SleepRegularitySummary | None = None,
    zone2: Zone2Summary | None = None,
    vitals: VitalsCheck | None = None,
    open_this_week: OpenThisWeek | None = None,
    life: LifeContext | None = None,
    insight_id: int | None = None,
) -> RenderedEmail:
    """The daily briefing: Coach notes in their slots, the rest from code (#241).

    ``content`` is the insight's Coach notes (``DailyBriefingEmail``, prompt v5), or
    ``None`` after a ``notes_fallback``: the email then carries its code blocks only,
    under a "Coach notes unavailable today" Notice. Content that does not validate is
    treated as no notes.

    ``steps`` is the code-rendered 7-day steps strip (#196), from the DB, not the LLM.
    ``hrv`` is today's health snapshot: the HRV line (#197) and last night's tiles are
    rendered from it by code.
    ``body`` is the code-rendered Body block (#198); None leaves it out.
    ``vo2max`` is the code-rendered 8-week VO2max block (#200); None, or no readings,
    leaves it out.
    ``resting_hr`` is the code-rendered Resting HR line under the HRV line (#201); None,
    or no 7-day avg, leaves it out.
    ``sleep_regularity`` is the code-rendered Wake time tile in Last night (#202); None,
    or too few nights, leaves it out.
    ``zone2`` is the code-rendered Zone 2 this week block (#203); None, or no zone data in
    either week, leaves it out.
    ``vitals`` is today's Vitals check (#319): its block carries the HRV and Resting HR
    lines, in Last night or, when it asks "Feeling ill?", at the top. None leaves only
    those lines.
    ``open_this_week`` is the week's work still owed (#233); None leaves it out. The
    options link to its sessions by id.
    ``life`` is today's Life context: its banner tops the email (#233). None, or an
    ordinary day, leaves it out.
    ``insight_id`` is the Insight this email renders: with Coach notes, the footer
    links its full analysis (#240).
    """
    if settings is None:
        settings = get_settings()
    notes = coach_notes(content, DailyBriefingEmail)
    options = options_view(notes.options, open_this_week) if notes else None
    return _rendered(
        "daily_briefing",
        "MyCoach — Daily Briefing",
        settings,
        {
            "notes": notes,
            "notes_unavailable": NOTES_UNAVAILABLE,
            "headline": headline_view(notes.readiness, notes.headline) if notes else None,
            "options_view": options,
            "recommended_chip": RECOMMENDED_CHIP,
            "last_night_view": last_night_view(hrv, sleep_regularity),
            "tonight_tips": tonight_view(notes.tonight) if notes else [],
            "steps": steps,
            "zone2": zone2,
            "dashboard_url": dashboard_url(settings),
            "vitals": vitals_view(
                vitals,
                settings,
                hrv_line=_format_hrv_line(hrv),
                rhr_line=_resting_hr_line(resting_hr),
            ),
            "body": _body_view(body, settings),
            "vo2max": vo2max,
            "open_week": open_week_view(open_this_week, pick=options.pick if options else None),
            "banner": life_banner(life),
            "life_context_url": life_context_url(settings),
            "full_analysis_url": (
                insight_url(settings, insight_id) if notes and insight_id is not None else None
            ),
        },
    )


def render_weekly_plan(
    summary: str,
    sessions: list[dict],
    week_start: str,
    availability_source: str | None = None,
    settings: Settings | None = None,  # type: ignore[type-arg]
    life: LifeContext | None = None,
    *,
    notes: Mapping[str, Any] | PlanNotes | None = None,
    notes_unavailable: bool = False,
) -> RenderedEmail:
    """The weekly training plan email.

    ``availability_source`` is ``"declared"`` or ``"default"`` (or None for plans
    generated before the standing-schedule feature existed). When ``"default"``,
    the email tells the reader the week was planned against their default
    schedule rather than something they set.

    ``life`` is the planned week's Life context: a trip touching the week marks its
    days on the week strip, and each trip or open illness gets a factual notice.

    ``notes`` are the plan's Coach notes (``PlanNotes``, prompt v5, #243): their focus
    is the lead (else ``summary``) and their Guardrails the week's rules. Each day card
    shows its focus (the session's ``notes``), then an exercise table (gym) or the
    block table (cardio ``details["blocks"]``), then its foot. ``notes_unavailable``
    says the cardio plan fell back: the email carries a "Coach notes unavailable"
    Notice.
    """
    if settings is None:
        settings = get_settings()
    monday = date.fromisoformat(week_start)
    plan_notes = coach_notes(notes, PlanNotes)
    return _rendered(
        "weekly_plan",
        "MyCoach — Weekly Plan",
        settings,
        {
            "summary": plan_notes.focus if plan_notes else summary,
            "guardrails": plan_notes.guardrails if plan_notes else [],
            "totals": plan_totals(sessions),
            "week_strip": week_strip(sessions, travel_days(life, monday)),
            "notices": [
                *life_context_notices(life, monday),
                *default_schedule_notices(availability_source, settings),
                *routine_error_notices(sessions, settings),
                *notes_unavailable_notices(notes_unavailable and plan_notes is None),
            ],
            "sessions": [plan_card(s, settings) for s in sessions],
            "week_label": _short_date(week_start),
            "availability_source": availability_source,
            "dashboard_url": dashboard_url(settings),
            "default_schedule_url": default_schedule_url(settings),
        },
    )


def render_no_availability(week_start: str, settings: Settings | None = None) -> RenderedEmail:
    """The "no plan generated" email for a week with no declared or default availability."""
    if settings is None:
        settings = get_settings()
    return _rendered(
        "no_availability",
        "MyCoach — No Plan Generated",
        settings,
        {
            "week_start": week_start,
            "default_schedule_url": default_schedule_url(settings),
        },
    )


def render_garmin_auth_failed(reason: str, settings: Settings | None = None) -> RenderedEmail:
    """The "MyCoach can't log in to Garmin" alert, with the client's reason."""
    if settings is None:
        settings = get_settings()
    return _rendered(
        "garmin_auth_failed",
        "MyCoach — Garmin login failed",
        settings,
        {"reason": reason, "dashboard_url": dashboard_url(settings)},
    )


def _format_last_upload(uploaded_at: datetime, settings: Settings) -> str:
    """Render a last-upload timestamp on the athlete's clock, e.g. "Aug 19 at 05:20" (#288)."""
    clock = current_clock()
    return clock.local(uploaded_at).strftime("%b %-d at %H:%M") + clock.zone_tag(uploaded_at)


def render_briefing_unavailable(
    day: str,
    failures: int,
    is_broken: bool,
    can_still_retry: bool,
    detail: str | None = None,
    last_upload: datetime | None = None,
    device_name: str | None = None,
    settings: Settings | None = None,
    *,
    steps: StepsSummary | None = None,
    hrv: dict | None = None,  # type: ignore[type-arg]
    body: BodySummary | None = None,
    vo2max: Vo2maxSummary | None = None,
    resting_hr: RestingHrSummary | None = None,
) -> RenderedEmail:
    """Tell the user why there is no briefing this morning.

    ``steps`` is the same code-rendered steps strip the briefing carries, so the
    numbers from the DB still reach the reader when the LLM could not run (#196).
    ``hrv`` is today's health snapshot, if any: its code-rendered HRV line still
    reaches the athlete when the LLM could not write a briefing (#197).
    ``body`` is the Body block (#198), ``vo2max`` the VO2max block (#200) and
    ``resting_hr`` the Resting HR line (#201), carried for the same reason.

    The wording turns entirely on ``is_broken``, because the two causes need
    opposite things from the reader. Absent data is theirs to fix — the watch
    uploads over Bluetooth only, so the actionable fact is when it last reached
    Garmin at all. A broken pipeline is ours; telling someone to check their
    Bluetooth when the real fault was a validation error in our own code is
    worse than sending nothing, so that branch says so plainly and names the
    error instead.

    ``failures`` counts errors only, never skips. A morning of four data-less
    skips followed by one real error is one error, and telling the reader we
    hit five would send them looking for a fault that isn't there. The
    data-absent branches quote no count at all: how many times we asked is our
    business, and the reader can only act on when their watch last synced.
    """
    if settings is None:
        settings = get_settings()

    if is_broken:
        attempt_word = "attempt" if failures == 1 else "attempts"
        headline = (
            f"MyCoach could not generate your briefing this morning — "
            f"{failures} {attempt_word} hit an error. This is a fault on our "
            f"side, not with your watch."
        )
    elif last_upload is not None:
        headline = (
            f"Your watch hasn't uploaded to Garmin since "
            f"{_format_last_upload(last_upload, settings)}. Check that Bluetooth is "
            f"on and that the Garmin Connect app has synced — MyCoach has nothing "
            f"to read your recovery from until it does."
        )
    else:
        headline = (
            "Garmin still has no recovery data for today. Check that Bluetooth "
            "is on and that the Garmin Connect app has synced."
        )

    if can_still_retry:
        next_step = (
            "MyCoach will keep checking every 15 minutes and will send your briefing "
            "as soon as the data lands. It stops generating at 14:00 — a briefing "
            "about this morning's recovery isn't worth much by the evening."
        )
    elif is_broken:
        next_step = (
            "Retries have stopped for today, so no further attempt will be made "
            "automatically. The dashboard's regenerate button still works once "
            "the cause is fixed."
        )
    else:
        next_step = (
            "The 14:00 cutoff has passed, so no briefing will be generated for "
            "today. Tomorrow's runs as normal once your watch has synced."
        )

    return _rendered(
        "briefing_unavailable",
        "MyCoach — No Briefing Today",
        settings,
        {
            "day": day,
            "headline": headline,
            "next_step": next_step,
            "detail": detail,
            "last_upload": (_format_last_upload(last_upload, settings) if last_upload else None),
            "device_name": device_name,
            "steps": steps,
            "dashboard_url": dashboard_url(settings),
            "hrv_line": _format_hrv_line(hrv),
            "rhr_line": _resting_hr_line(resting_hr),
            "body": _body_view(body, settings),
            "vo2max": vo2max,
        },
    )


def _post_workout_eyebrow(activity: Mapping[str, Any] | None, activity_title: str) -> str:
    """ "Swim · Pool swim": the activity's sport, then its title."""
    sport = (activity or {}).get("sport")
    if not sport:
        return activity_title
    return f"{sport_display(str(sport)).label} · {activity_title}"


def render_post_workout(
    content: Mapping[str, Any] | PostWorkoutEmail | None,
    activity_title: str,
    settings: Settings | None = None,
    *,
    activity: Mapping[str, Any] | None = None,
    week: WeekCompletion | None = None,
    life: LifeContext | None = None,
    open_this_week: OpenThisWeek | None = None,
    insight_id: int | None = None,
    planned: Mapping[str, Any] | None = None,
    sets: Sequence[Mapping[str, Any]] | None = None,
    history: Sequence[Mapping[str, Any]] | None = None,
) -> RenderedEmail:
    """The post-workout email: Coach notes in their slots, the rest from code (#238).

    ``content`` is the insight's Coach notes (``PostWorkoutEmail``, prompt v5), or
    ``None`` after a ``notes_fallback``: the email then carries its code blocks only,
    under a "Coach notes unavailable today" Notice. Content that does not validate is
    treated as no notes.

    ``activity`` is the analysed activity; ``week`` is its week's Completion, computed
    at send time: together they say what the activity did for its week (#235). Either
    None leaves that line out. ``life`` is the Life context of the activity's day: a
    ramp-back or travel day chips the verdict. ``open_this_week`` closes the email as
    a compact list; None (no plan this week) leaves it out.

    ``insight_id`` is the Insight revision this email renders: with Coach notes, the
    CTA opens its full analysis (#240). Without either, the CTA opens the dashboard.

    ``planned`` (the planned session the activity answers), ``sets`` (its performed
    sets, with their prescriptions) and ``history`` (the similar activities, newest
    first) feed the code-rendered stat grid, zone bar and trend (#239).
    """
    if settings is None:
        settings = get_settings()
    notes = coach_notes(content, PostWorkoutEmail)
    full_analysis = (
        insight_url(settings, insight_id) if notes is not None and insight_id is not None else None
    )
    return _rendered(
        "post_workout",
        f"MyCoach — Post-Workout: {activity_title}",
        settings,
        {
            "notes": notes,
            "notes_unavailable": NOTES_UNAVAILABLE,
            "eyebrow": _post_workout_eyebrow(activity, activity_title),
            "blocks": block_rows(notes.next_session) if notes else [],
            "zone_chip": tip_chip(notes.zone_note) if notes and notes.zone_note else None,
            "ready_chip": ready_chip(notes.ready_in_hours) if notes else None,
            "dashboard_url": dashboard_url(settings),
            "full_analysis_url": full_analysis,
            "week_status": week_status(week, activity),
            "life_chip": life_chip(life),
            "open_week": open_week_view(open_this_week),
            "grid": stat_grid(stat_tiles(activity, planned=planned, sets=sets, history=history)),
            "zones": zone_bar(activity, session_intent(activity, planned, week)),
            "trend": trend_table(activity, history),
        },
    )


def _short_date(iso_day: str) -> str:
    """ "2026-11-02" → "2 Nov"."""
    day = date.fromisoformat(iso_day)
    return f"{day.day} {day:%b}"


def render_weekly_recap(
    content: Mapping[str, Any] | WeeklyRecapEmail | None,
    week_start: str,
    settings: Settings | None = None,
    adherence: Mapping[str, Any] | None = None,
    episodes: Sequence[Episode] | None = None,
    today: date | None = None,
    health_days_missing: int | None = None,
    garmin_auth_failed: bool = False,
    *,
    health_week: Sequence[Mapping[str, Any]] | None = None,
    gym_sets: Sequence[Mapping[str, Any]] | None = None,
    strength_minutes: StrengthMinutesSummary | None = None,
    has_mesocycle: bool | None = None,
    plan_failed: bool = False,
    insight_id: int | None = None,
) -> RenderedEmail:
    """The weekly recap: Coach notes in their slots, every number from code (#242).

    ``content`` is the insight's Coach notes (``WeeklyRecapEmail``, prompt v5), or
    ``None`` after a ``notes_fallback``: the code blocks then go out under a "Coach
    notes unavailable today" Notice. Content that does not validate counts as none.

    ``adherence`` is the recapped week's Completion, from the DB, not the LLM:
    it leads the email as the hero (#232), above the coach's summary.
    ``episodes`` are the Life context episodes touching the week; None (not
    read) leaves the Life context section out rather than claim there were none.
    ``health_days_missing`` (days of the week with no health snapshot, None if
    unread) and ``garmin_auth_failed`` feed the cause quick replies (#237);
    ``today`` caps their illness prefill at yesterday.
    ``health_week`` (the week's health snapshots) gives the recovery tiles and load
    values, ``gym_sets`` (its gym log) the top sets, ``strength_minutes`` the line above
    them (#320); ``has_mesocycle`` (None if unread)
    and ``plan_failed`` (the last weekly-plan run failed) the setup notices.
    ``insight_id`` is the recap Insight this email renders: with Coach notes, "Full
    recap →" opens its full analysis (#240); otherwise the dashboard.
    """
    if settings is None:
        settings = get_settings()
    if today is None:
        today = current_clock().today()
    notes = coach_notes(content, WeeklyRecapEmail)
    full_recap = (
        insight_url(settings, insight_id) if notes is not None and insight_id is not None else None
    )
    return _rendered(
        "weekly_recap",
        "MyCoach — Weekly Recap",
        settings,
        {
            "full_recap_url": full_recap or dashboard_url(settings),
            "notes": notes,
            "notes_unavailable": NOTES_UNAVAILABLE,
            "quick_replies": quick_replies(
                adherence,
                episodes,
                date.fromisoformat(week_start),
                today,
                settings,
                health_days_missing,
                garmin_auth_failed,
            ),
            "week_label": _short_date(week_start),
            "dashboard_url": dashboard_url(settings),
            "hero": completion_hero(adherence),
            "sessions": session_rows(
                adherence, recap_session_notes(notes.session_notes, adherence) if notes else None
            ),
            "extras": extra_rows(adherence),
            "episodes": None if episodes is None else [episode_line(e) for e in episodes],
            "log_episode_url": log_episode_url(settings, week_start),
            "recovery_tiles": recovery_tiles(health_week),
            "lifts": lift_rows(gym_sets, notes.lift_notes if notes else ()),
            "strength_minutes": strength_minutes_line(strength_minutes),
            "loads": load_rows(health_week),
            "setup_notices": setup_notices(
                settings.app_base_url, has_mesocycle=has_mesocycle, plan_failed=plan_failed
            ),
        },
    )


send_daily_briefing = _sends(render_daily_briefing)
send_weekly_plan = _sends(render_weekly_plan)
send_no_availability = _sends(render_no_availability)
send_garmin_auth_failed = _sends(render_garmin_auth_failed)
send_briefing_unavailable = _sends(render_briefing_unavailable)
send_post_workout = _sends(render_post_workout)
send_weekly_recap = _sends(render_weekly_recap)
