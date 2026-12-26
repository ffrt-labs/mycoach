"""Scheduled job functions for the daily coaching pipeline.

Each job creates its own async DB session, runs the relevant pipeline step,
and logs results. Jobs are designed to be idempotent — they skip gracefully
if the output already exists for the current day/week.
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.clock import current_clock
from mycoach.coaching.athlete import athlete_id_for
from mycoach.coaching.body import BodySummary
from mycoach.coaching.context import (
    OpenThisWeek,
    find_matching_planned_session,
    get_activity_with_details,
    get_body_summary,
    get_gym_details_for_week,
    get_mesocycle_context,
    get_open_this_week,
    get_similar_activities,
    get_week_completion,
)
from mycoach.coaching.engine import CoachingEngine
from mycoach.coaching.exceptions import (
    InsufficientHealthData,
    NoAvailabilityConfigured,
    PipelineSkip,
)
from mycoach.coaching.health_events import (
    dispatch,
    post_workout_on_revised,
    post_workout_on_settled,
)
from mycoach.coaching.life_context import (
    LifeContext,
    episodes_between,
    life_context_for,
    recovery_signals,
)
from mycoach.coaching.resting_hr import RestingHrSummary, load_resting_hr_summary
from mycoach.coaching.sleep_regularity import (
    SleepRegularitySummary,
    load_sleep_regularity_summary,
)
from mycoach.coaching.steps import StepsSummary, load_steps_summary
from mycoach.coaching.strength_minutes import load_strength_minutes
from mycoach.coaching.vitals_check import load_vitals_check
from mycoach.coaching.vo2max import Vo2maxSummary, load_vo2max_summary
from mycoach.coaching.week_completion import WeekCompletion
from mycoach.coaching.zone2 import Zone2Summary, load_zone2_summary
from mycoach.config import get_settings
from mycoach.database import async_session
from mycoach.email.plan_views import plan_coach_notes
from mycoach.email.sender import (
    EmailSendError,
    send_briefing_unavailable,
    send_daily_briefing,
    send_garmin_auth_failed,
    send_no_availability,
    send_post_workout,
    send_weekly_plan,
    send_weekly_recap,
)
from mycoach.health.events import CanonicalActivityRevised, CanonicalActivitySettled, HealthEvent
from mycoach.localtime import WEEKDAY_NAMES
from mycoach.models.coaching import CoachingInsight
from mycoach.models.job_run import JobRun
from mycoach.models.plan import PlannedSession
from mycoach.models.user import User
from mycoach.scheduler.briefing_window import (
    BRIEFING_ALERT_JOB,
    BRIEFING_JOB,
    GENERATE_CUTOFF,
    BriefingWindow,
    load_briefing_window,
)
from mycoach.scheduler.due import week_of
from mycoach.scheduler.weeks import SCHEDULER_USER_ID, plan_week_start, recap_week_start
from mycoach.sources.base import ImportResult
from mycoach.sources.garmin.source import DeviceUpload, GarminSource

logger = logging.getLogger(__name__)

T = TypeVar("T")

USER_ID = SCHEDULER_USER_ID


def _run_async(coro):  # type: ignore[no-untyped-def]
    """Run an async coroutine from a sync APScheduler job."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


GARMIN_SYNC_JOB = "garmin_sync"
GARMIN_AUTH_ALERT_JOB = "garmin_auth_alert"


class GarminAuthError(RuntimeError):
    """MyCoach could not log in to Garmin Connect, after its own recovery attempt.

    The message carries the client's reason, since ``JobRun.error``, the briefing skip
    reason and the alert email are where a reader will look for it.
    """

    PREFIX = "Garmin authentication failed:"

    def __init__(self, reason: str) -> None:
        super().__init__(f"{self.PREFIX} {reason}")
        self.reason = reason


class EmailDeliveryError(RuntimeError):
    """An email a job meant to send did not go out.

    Raised by ``_deliver`` so an undelivered email reaches ``_record_run`` as an
    ordinary failure — jobs previously discarded the send outcome, logging
    "email sent" for a send that never happened. The message names the email and
    the cause, because ``JobRun.error`` is all a reader gets.
    """


@dataclass
class _Delivery:
    """Per-run tally of whether any email actually went out."""

    delivered: bool = False


# Set by ``_record_run`` for the duration of one job body, so ``_deliver`` can
# note a successful send from wherever in the body it happens without every job
# threading the fact back through both its return value and its exceptions. That
# matters for the post-workout batch, which can deliver one email and still fail
# the run on another — the exception would otherwise lose the delivery.
_current_delivery: ContextVar[_Delivery | None] = ContextVar("job_email_delivery", default=None)


def _deliver(send: Callable[[], bool], email_label: str) -> None:
    """Attempt one email send, recording the outcome and failing if nothing went out.

    ``send`` is the zero-argument send call. Either way it fails to deliver is a
    real failure rather than something to log over, and the two ways differ in
    what a reader has to do about them: an ``EmailSendError`` is a backend that
    refused and said why, while a False return is no backend having been
    available to try — a configuration fault. Both are re-raised naming the
    email and the cause, since the run's error column is the only durable
    account. A True return is noted on the run as delivery having happened.

    The "email sent" log line lives here rather than at the call sites so it can
    only ever follow a send that actually reported success — the bug this helper
    exists to prevent was exactly that line being logged unconditionally.
    """
    try:
        sent = send()
    except EmailSendError as e:
        raise EmailDeliveryError(f"{email_label} email send failed — {e}") from e
    if not sent:
        raise EmailDeliveryError(
            f"{email_label} email send failed — no email backend was available to "
            f"attempt it (check MYCOACH_EMAIL_ENABLED and the Resend/SMTP settings)"
        )
    delivery = _current_delivery.get()
    if delivery is not None:
        delivery.delivered = True
    logger.info("Scheduler: %s email sent", email_label)


async def _record_run(job_name: str, coro, local_day: date | None = None) -> None:  # type: ignore[no-untyped-def]
    """Run a job body, timing it and recording its outcome durably.

    ``local_day`` is the athlete's local day the run is for: the slot's day when the
    tick ran it (a slot a switch skipped runs on the next day's clock but counts for its
    own), today on the athlete's clock otherwise. It is stored with its week and the zone
    the clock is on now, never recomputed (#288).

    Writes one append-only ``JobRun`` row — job identifier, start time,
    duration, status (``success`` / ``skipped`` / ``failed``), error detail on
    failure, skip reason on skip, and whether an email was delivered — and
    emits a structured log line carrying the same facts except the skip
    reason, which the log line already carries inline. A ``PipelineSkip`` is a
    deliberate no-op (``skipped``); every other exception is a real failure
    (``failed``). Exceptions never propagate out to the scheduler.

    Delivery is read off the run's ``_Delivery`` tally rather than the body's
    return value, so it is recorded however the body exited — including a batch
    that delivered one email and then failed on another.
    """
    started_at = datetime.utcnow()
    clock = current_clock()
    local_day = local_day or clock.today(started_at)
    zone = clock.zone_at(started_at).key
    start = time.perf_counter()
    status = "success"
    detail: str | None = None  # skip reason or failure message, for the log line
    failure: Exception | None = None
    delivery = _Delivery()
    token = _current_delivery.set(delivery)
    try:
        await coro
    except PipelineSkip as e:
        status = "skipped"
        detail = str(e)
    except Exception as e:  # noqa: BLE001 - outcome is recorded, not re-raised
        status = "failed"
        detail = str(e)
        failure = e
    finally:
        _current_delivery.reset(token)
    duration_ms = int((time.perf_counter() - start) * 1000)

    # The row's error column is failure detail only, per the spec; a skip's
    # reason is persisted separately in skip_reason instead.
    error = detail if status == "failed" else None
    skip_reason = detail if status == "skipped" else None

    async with async_session() as session:
        session.add(
            JobRun(
                job_name=job_name,
                started_at=started_at,
                duration_ms=duration_ms,
                status=status,
                error=error,
                skip_reason=skip_reason,
                email_delivered=delivery.delivered,
                local_day=local_day,
                local_week=week_of(local_day),
                timezone=zone,
            )
        )
        await session.commit()

    extra = {
        "job_name": job_name,
        "job_status": status,
        "job_error": error,
        "duration_ms": duration_ms,
        "email_delivered": delivery.delivered,
    }
    if status == "failed":
        logger.error("Scheduler: %s failed", job_name, exc_info=failure, extra=extra)
    elif status == "skipped":
        logger.info("Scheduler: %s skipped — %s", job_name, detail, extra=extra)
    else:
        logger.info("Scheduler: %s succeeded", job_name, extra=extra)


def _run_recorded_job(job_name: str, coro, day: date | None = None) -> None:  # type: ignore[no-untyped-def]
    """Sync entry point for a recorded job — the single call site per job."""
    _run_async(_record_run(job_name, coro, day))


async def _get_user_email_pref(pref_field: str) -> bool:
    """Check if user has a specific email preference enabled."""
    if not get_settings().emails_on:
        return False
    async with async_session() as session:
        result = await session.execute(select(User).where(User.id == USER_ID))
        user = result.scalar_one_or_none()
        if user is None:
            return False
        return bool(getattr(user, pref_field, False))


def job_garmin_sync(day: date | None = None) -> None:
    """Sync health and activity data from Garmin Connect."""
    logger.info("Scheduler: starting Garmin sync")
    _run_recorded_job(GARMIN_SYNC_JOB, _scheduled_garmin_sync(), day)


async def _scheduled_garmin_sync() -> None:
    """The daily sync, emailing the user when Garmin won't let MyCoach in.

    A login failure that the client could not recover from needs a person (a changed
    password, MFA, a rate limit that won't clear), and nothing else would say so: the
    briefing carries on from older data. The alert hangs off this once-a-day job rather
    than the 15-minute briefing poll, so it is sent at most once a day without any state
    of its own. It is recorded as its own run, so a failed send cannot hide the sync's
    own failure.
    """
    try:
        await _garmin_sync()
    except GarminAuthError as e:
        await _record_run(GARMIN_AUTH_ALERT_JOB, _garmin_auth_alert(e.reason))
        raise


async def _garmin_auth_alert(reason: str) -> None:
    if not get_settings().emails_on:
        raise PipelineSkip("email is switched off — no Garmin login alert to send")
    _deliver(partial(send_garmin_auth_failed, reason=reason), "Garmin login alert")


async def _garmin_sync(days: int | None = None) -> ImportResult:
    """Fetch and import a window of Garmin data, returning what was imported.

    The window is wider than "since the last run" on purpose: Garmin uploads
    can arrive a day or more late, and ``import_health_snapshot`` fills nulls
    on re-fetch, so re-asking for a day we already have can only improve it.
    """
    if days is None:
        days = get_settings().scheduler_sync_lookback_days

    source = GarminSource()
    if not await source.authenticate():
        raise GarminAuthError(source.auth_error)

    async with async_session() as session:
        athlete_id = await athlete_id_for(session, USER_ID)
    since = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    since = since - timedelta(days=days)

    # Fetch, import, link Garmin onto gym canonical activities (non-destructive; #185) and
    # settle the activities whose deadline has passed, all in health's own transactions.
    # The settlement check lives here, not on a cron of its own: this is the job whose new
    # data is what reconciles an activity (#112).
    outcome = await health.sync_garmin(athlete_id, source, since=since)
    result = outcome.result
    logger.info(
        "Scheduler: Garmin sync complete — health=%d, activities=%d, merged=%d, events=%d",
        result.health_snapshots_created,
        result.activities_created,
        outcome.link.linked,
        len(outcome.events),
    )
    # Health has committed. Only now do its events reach coaching, each handler isolated: a
    # failing one is logged and never fails the sync (ADR 0002).
    await _dispatch_health_events(outcome.events)
    # ``fetch_and_import`` already worked out which endpoints failed and
    # which days came back empty; logging only the three counts threw that
    # away, and re-deriving it later cost four ad-hoc probe scripts. A
    # counts-only line cannot distinguish "Garmin returned nulls" from
    # "every call raised", and those need opposite responses.
    for error in result.errors or []:
        logger.warning("Scheduler: Garmin sync detail — %s", error)
    return result


async def _notify_post_workout(insight: CoachingInsight, activity_external_id: str) -> None:
    """Email a freshly produced post-workout analysis, if the user wants it."""
    if not await _get_user_email_pref("email_post_workout"):
        return
    async with async_session() as session:
        athlete_id = await athlete_id_for(session, USER_ID)
    activity = await health.get_activity(athlete_id, activity_external_id)
    title = activity["title"] if activity else activity_external_id
    views = await _post_workout_week_and_life(activity)
    _deliver(
        partial(
            send_post_workout,
            json.loads(insight.content),
            title,
            insight_id=insight.id,
            **views,
        ),
        f"post-workout activity {activity_external_id}",
    )


def _activity_day(activity: dict[str, Any], today: date) -> date:
    """The day the activity started (as Completion places it), else ``today``."""
    start = activity.get("start_time")
    return datetime.fromisoformat(str(start)).date() if start else today


async def _week_of(day: date, today: date) -> WeekCompletion | None:
    async with async_session() as session:
        return await get_week_completion(
            session, USER_ID, day - timedelta(days=day.weekday()), today=today
        )


async def _life_on(day: date) -> LifeContext:
    async with async_session() as session:
        return await life_context_for(session, USER_ID, day, day, today=day)


async def _planned_for(activity: dict[str, Any]) -> dict[str, Any] | None:
    async with async_session() as session:
        return await find_matching_planned_session(session, activity, USER_ID)


async def _history_of(activity: dict[str, Any]) -> list[dict[str, Any]]:
    async with async_session() as session:
        return await get_similar_activities(
            session, USER_ID, activity["sport"], activity["external_id"]
        )


async def _sets_of(activity: dict[str, Any]) -> list[dict[str, Any]]:
    async with async_session() as session:
        _, sets = await get_activity_with_details(session, activity["external_id"], USER_ID)
        return sets


async def _post_workout_numbers(activity: dict[str, Any] | None) -> dict[str, Any]:
    """The post-workout email's ``planned``/``sets``/``history`` (#239): what its stat
    grid, zone target and trend are computed from. Best-effort, like the week's."""
    if activity is None:
        return {"planned": None, "sets": None, "history": None}
    external_id = activity["external_id"]
    return {
        "planned": await _or_none(f"{external_id}'s planned session", _planned_for(activity)),
        "sets": await _or_none(f"{external_id}'s sets", _sets_of(activity))
        if activity.get("sport") == "gym"
        else None,
        "history": await _or_none(f"{external_id}'s history", _history_of(activity)),
    }


async def _post_workout_week_and_life(activity: dict[str, Any] | None) -> dict[str, Any]:
    """The post-workout email's ``activity``/``week``/``life``/``open_this_week`` (#235).

    ``week`` is the activity's week Completion and ``life`` its day's Life context, so
    a catch-up email about Sunday's run still speaks of Sunday's week; ``open_this_week``
    is what is open as of the send. Best-effort like the briefing's: a failed read
    leaves its block out of the email.
    """
    today = current_clock().today()
    views: dict[str, Any] = {
        "activity": activity,
        "week": None,
        "life": None,
        "open_this_week": await _or_none("open this week", _open_this_week(today)),
    }
    if activity is not None:
        day = _activity_day(activity, today)
        views["week"] = await _or_none(f"{day}'s week", _week_of(day, today))
        views["life"] = await _or_none(f"{day}'s life context", _life_on(day))
    views.update(await _post_workout_numbers(activity))
    return views


async def _dispatch_health_events(events: list[HealthEvent]) -> None:
    """Hand health's events to coaching's handlers: Settled -> final post-workout coaching,
    Revised -> a retained Insight revision when a prompt field changed."""
    outcome = await dispatch(
        events,
        {
            CanonicalActivitySettled: [
                post_workout_on_settled(USER_ID, notify=_notify_post_workout)
            ],
            CanonicalActivityRevised: [post_workout_on_revised(USER_ID)],
        },
    )
    for failure in outcome.failures:
        logger.error(
            "Scheduler: %s handler failed for event %s: %s",
            failure.event_type,
            failure.event_id,
            failure.error,
        )


def job_daily_briefing_poll(day: date | None = None) -> None:
    """One tick of the daily-briefing retry loop.

    Registered on a 15-minute cron across the whole window rather than as a
    single 09:30 entry. Whether a given tick does anything is decided from
    ``job_runs``, not from the trigger, so a container restart mid-window
    neither duplicates a briefing nor loses the day — see
    ``mycoach.scheduler.briefing_window``.
    """
    _run_async(_daily_briefing_poll())


async def _daily_briefing_poll() -> None:
    """Decide from today's runs whether to generate, alert, both, or neither.

    Deliberately *not* wrapped in ``_record_run``: a tick that decides to do
    nothing must leave no trace, or the 15-minute poll would write ~44 rows a
    day into the very table the decision is read from, and every attempt count
    it derives would be nonsense. Only real work — an attempt, or an alert —
    records a run.
    """
    async with async_session() as session:
        window = await load_briefing_window(session)

    if window.should_generate:
        logger.info(
            "Scheduler: daily briefing attempt %d for %s",
            window.attempts + 1,
            window.day,
        )
        await _record_run(BRIEFING_JOB, _daily_briefing(window.day), window.day)
        # Re-read rather than reason forward from the old state: the attempt
        # just made is exactly the one that decides whether an alert is due,
        # and its outcome is only knowable from the row it wrote.
        async with async_session() as session:
            window = await load_briefing_window(session)

    if window.should_alert:
        await _record_run(BRIEFING_ALERT_JOB, _briefing_alert(window), window.day)


async def _daily_briefing(today: date | None = None) -> None:
    """Sync fresh Garmin data, then generate the briefing from it.

    The sync is part of the job rather than a separate cron entry because the
    coupling is real: a briefing about last night's sleep is meaningless
    without last night's sleep, and the standalone 06:00 sync runs before
    Garmin has finalised it. Encoding that in the job beats spacing two crons
    and hoping.

    ``today`` is the local day the poll decided to brief on, so every attempt
    in a window targets the same day even if one straddles midnight. Today only
    — an older day is never backfilled.

    The empty-data guard is *not* here. It lives in
    ``CoachingEngine.generate_daily_briefing`` so this job, the retry loop and
    the dashboard button all get the same answer; this body only decorates the
    resulting skip with what the sync saw.
    """
    today = today or current_clock().today()

    # A sync failure is not a reason to withhold a briefing — yesterday's data
    # may well be enough, and the failure is recorded either way. Only the
    # engine's guard, below, decides whether there is anything to brief on.
    sync_errors: list[str] = []
    try:
        # A narrow lookback, unlike the standalone 06:00 sync's seven days. This
        # runs on every tick of a 15-minute poll, and a seven-day window is
        # ~80 Garmin requests — ~1,400 a day on a day with no data, against an
        # account the whole loop depends on staying unthrottled. Recovering
        # older late uploads is the 06:00 sync's job; this one only needs the
        # day it is briefing about and the night either side of it.
        sync_result = await _garmin_sync(days=get_settings().scheduler_briefing_sync_lookback_days)
        sync_errors = list(sync_result.errors or [])
    except Exception as e:  # recorded, and the briefing may still be viable
        # This wraps the health seam and event dispatch too, so keep the traceback: a bug
        # there must not read as an ordinary Garmin outage.
        logger.exception("Scheduler: pre-briefing Garmin sync failed — %s", e)
        sync_errors = [f"Garmin sync raised: {e}"]

    engine = CoachingEngine()
    async with async_session() as session:
        try:
            insight = await engine.generate_daily_briefing(session, USER_ID, today=today)
        except InsufficientHealthData as e:
            # The sync detail is folded into the skip reason here and nowhere
            # else. It is the answer to the question this whole retry loop is
            # for — "did Garmin return nulls, or did every call raise?" — and
            # ``job_runs.skip_reason`` is the only place a reader will look for
            # it days later.
            raise InsufficientHealthData(_with_sync_detail(str(e), sync_errors)) from e

        logger.info("Scheduler: daily briefing generated")

        if await _get_user_email_pref("email_daily_briefing"):
            content = json.loads(insight.content)
            numbers = await _code_rendered_numbers(today)
            views = await _briefing_week_and_life(today, numbers["hrv"], numbers["resting_hr"])
            # The Wake time tile sits in Last night, which only the briefing has (#202).
            regularity = await _or_none("sleep regularity", _sleep_regularity_summary(today))
            # Zone 2 this week is the briefing's alone, not the unavailable email's (#203).
            zone2 = await _or_none("Zone 2 minutes", _zone2_summary(today))
            vitals = await _or_none("the Vitals check", load_vitals_check(session, USER_ID, today))
            _deliver(
                partial(
                    send_daily_briefing,
                    content,
                    **numbers,
                    **views,
                    sleep_regularity=regularity,
                    zone2=zone2,
                    vitals=vitals,
                    insight_id=insight.id,
                ),
                "daily briefing",
            )


async def _todays_health(day: date) -> dict[str, Any]:
    """The day's health snapshot: the HRV line is rendered from it (#197)."""
    async with async_session() as session:
        athlete_id = await athlete_id_for(session, USER_ID)
    return await health.get_today_health(athlete_id, day)


async def _steps_summary(day: date) -> StepsSummary:
    async with async_session() as session:
        return await load_steps_summary(
            session, USER_ID, day, target=get_settings().steps_daily_target
        )


async def _body_summary() -> BodySummary:
    async with async_session() as session:
        return await get_body_summary(session, USER_ID)


async def _vo2max_summary(day: date) -> Vo2maxSummary:
    async with async_session() as session:
        return await load_vo2max_summary(session, USER_ID, day)


async def _resting_hr_summary(day: date) -> RestingHrSummary:
    async with async_session() as session:
        return await load_resting_hr_summary(session, USER_ID, day)


async def _sleep_regularity_summary(day: date) -> SleepRegularitySummary:
    async with async_session() as session:
        return await load_sleep_regularity_summary(session, USER_ID, day)


async def _zone2_summary(day: date) -> Zone2Summary:
    async with async_session() as session:
        return await load_zone2_summary(
            session, USER_ID, day, target=get_settings().zone2_weekly_target_minutes
        )


async def _or_none(what: str, read: Awaitable[T]) -> T | None:
    """``read``'s result, or None (logged) if it raises."""
    try:
        return await read
    except Exception:
        logger.exception("Scheduler: could not read %s for the email", what)
        return None


async def _code_rendered_numbers(day: date) -> dict[str, Any]:
    """The ``steps``/``hrv``/``body``/``vo2max``/``resting_hr`` keywords of both briefing
    emails, read from the DB.

    Each read is best-effort: those numbers decorate an email that must go out
    regardless, so a failed read is logged and leaves its block out (#196-#198,
    #200-#201).
    """
    return {
        "steps": await _or_none("steps", _steps_summary(day)),
        "hrv": await _or_none(f"{day}'s health", _todays_health(day)),
        "body": await _or_none("the body summary", _body_summary()),
        "vo2max": await _or_none("VO2max", _vo2max_summary(day)),
        "resting_hr": await _or_none("resting HR", _resting_hr_summary(day)),
    }


async def _open_this_week(day: date) -> OpenThisWeek | None:
    async with async_session() as session:
        return await get_open_this_week(session, USER_ID, day)


async def _life_today(
    day: date, health_today: dict[str, Any] | None, resting_hr: RestingHrSummary | None
) -> LifeContext:
    """``day``'s Life context, as the briefing reads it: recovery data (``day``'s
    snapshot and resting HR summary, the ones the email shows) may only extend a
    ramp-back, never shorten it."""
    async with async_session() as session:
        return await life_context_for(
            session,
            USER_ID,
            day,
            day,
            today=day,
            recovery=recovery_signals(health_today or {}, resting_hr),
        )


async def _briefing_week_and_life(
    day: date, health_today: dict[str, Any] | None, resting_hr: RestingHrSummary | None
) -> dict[str, Any]:
    """The daily briefing's ``open_this_week`` and ``life`` keywords (#233).

    Best-effort like the numbers: a failed read leaves its block out of the email.
    """
    return {
        "open_this_week": await _or_none("open this week", _open_this_week(day)),
        "life": await _or_none(f"{day}'s life context", _life_today(day, health_today, resting_hr)),
    }


def _with_sync_detail(reason: str, sync_errors: list[str]) -> str:
    """Append what the pre-briefing sync reported to a skip reason.

    Truncated, because ``skip_reason`` is read by a human in a table: a
    seven-day lookback can produce one line per day per failing endpoint, and
    the first few say everything the rest repeat.
    """
    if not sync_errors:
        return reason
    shown = sync_errors[:3]
    suffix = "; ".join(shown)
    if len(sync_errors) > len(shown):
        suffix += f"; (+{len(sync_errors) - len(shown)} more)"
    return f"{reason} | sync reported: {suffix}"


async def _briefing_alert(window: BriefingWindow) -> None:
    """Email the user that this morning has produced no briefing.

    Runs under ``_record_run`` as ``daily_briefing_alert``, which is what makes
    "at most one email per day" true without any state of its own: the next
    poll sees the recorded run and stands down.

    The last-upload lookup is best-effort and deliberately skipped when the
    fault is ours — asking Garmin when the watch last synced is neither
    relevant to a validation error nor worth the round trip.
    """
    if not await _get_user_email_pref("email_daily_briefing"):
        raise PipelineSkip("daily briefing email is switched off — no alert to send")

    upload = None if window.is_broken else await _last_device_upload()
    numbers = await _code_rendered_numbers(window.day)

    _deliver(
        partial(
            send_briefing_unavailable,
            day=window.day.strftime("%A, %B %-d"),
            failures=window.failed_attempts,
            is_broken=window.is_broken,
            can_still_retry=(window.now.time() < GENERATE_CUTOFF and not window.budget_exhausted),
            detail=window.last_detail,
            last_upload=upload.uploaded_at if upload else None,
            device_name=upload.device_name if upload else None,
            **numbers,
        ),
        "briefing unavailable",
    )


async def _last_device_upload() -> DeviceUpload | None:
    """Ask Garmin when the watch last uploaded, or None if it won't say."""
    source = GarminSource()
    if not await source.authenticate():
        logger.warning("Scheduler: Garmin auth failed during briefing alert: %s", source.auth_error)
        return None
    return source.get_last_device_upload()


def job_weekly_plan(day: date | None = None) -> None:
    """Generate the weekly training plan (runs Sunday evening for next week).

    ``day`` is the local day of the slot, which a switch can make yesterday's
    (a Sunday plan caught up on Monday's clock is still next week's plan)."""
    logger.info("Scheduler: generating weekly plan")
    _run_recorded_job("weekly_plan", _weekly_plan(day), day)


async def _weekly_plan(today: date | None = None) -> None:
    engine = CoachingEngine()
    today = today or current_clock().today()
    next_monday = plan_week_start(today)

    async with async_session() as session:
        try:
            plan = await engine.generate_weekly_plan(session, USER_ID, next_monday)
        except NoAvailabilityConfigured:
            # Caught here, before it propagates to _record_run, so the "we
            # couldn't plan your week" email can still go out — the skip is
            # re-raised afterwards so the run is recorded as skipped as usual.
            if await _get_user_email_pref("email_weekly_plan"):
                _deliver(
                    partial(send_no_availability, week_start=str(next_monday)),
                    "no-availability",
                )
            raise
        logger.info("Scheduler: weekly plan generated for %s", next_monday)

        if await _get_user_email_pref("email_weekly_plan"):
            result = await session.execute(
                select(PlannedSession)
                .where(PlannedSession.plan_id == plan.id)
                .order_by(PlannedSession.day_of_week)
            )
            sessions = result.scalars().all()
            session_dicts = [
                {
                    "day_of_week": s.day_of_week,
                    "day_name": WEEKDAY_NAMES[s.day_of_week],
                    "title": s.title,
                    "sport": s.sport,
                    "duration_minutes": s.duration_minutes,
                    "intent": s.intent,
                    "notes": s.notes,
                    "details": json.loads(s.details) if s.details else None,
                    "generation_error": s.generation_error,
                }
                for s in sessions
            ]
            # The planned week's trips and illness, for the strip and its notices (#234);
            # best-effort like the briefing's numbers.
            life = await _or_none(
                "life context",
                life_context_for(
                    session, USER_ID, next_monday, next_monday + timedelta(days=6), today=today
                ),
            )
            # The cardio plan's Coach notes (#243), by the plan page's rule (#249).
            plan_notes = plan_coach_notes(plan, sessions)
            _deliver(
                partial(
                    send_weekly_plan,
                    summary=plan.summary or "",
                    sessions=session_dicts,
                    week_start=str(next_monday),
                    availability_source=plan.availability_source,
                    life=life,
                    notes=plan_notes.notes if plan_notes else None,
                    notes_unavailable=plan_notes is not None and plan_notes.fell_back,
                ),
                "weekly plan",
            )


def job_weekly_recap(day: date | None = None) -> None:
    """Generate the weekly recap (runs Monday morning for the previous week)."""
    logger.info("Scheduler: generating weekly recap")
    _run_recorded_job("weekly_recap", _weekly_recap(day), day)


async def _health_days_missing(week_start: date, today: date) -> int:
    """How many of the week's days up to yesterday have no health snapshot."""
    days = [week_start + timedelta(days=i) for i in range(7)]
    days = [d for d in days if d < today]
    async with async_session() as session:
        athlete_id = await athlete_id_for(session, USER_ID)
    snapshots = await health.list_snapshots(athlete_id, week_start, until=today)
    synced = {date.fromisoformat(s["snapshot_date"]) for s in snapshots}
    return sum(d not in synced for d in days)


async def _garmin_login_failing() -> bool:
    """Whether the last scheduled Garmin sync failed because Garmin refused the login."""
    async with async_session() as session:
        last = await session.scalar(
            select(JobRun)
            .where(JobRun.job_name == GARMIN_SYNC_JOB)
            .order_by(JobRun.started_at.desc())
            .limit(1)
        )
    return (
        last is not None
        and last.status == "failed"
        and (last.error or "").startswith(GarminAuthError.PREFIX)
    )


async def _week_health(week_start: date) -> list[dict[str, Any]]:
    """The recapped week's health snapshots, for its recovery tiles and load (#242)."""
    async with async_session() as session:
        athlete_id = await athlete_id_for(session, USER_ID)
    return await health.list_snapshots(athlete_id, week_start, until=week_start + timedelta(days=7))


async def _has_mesocycle(session: AsyncSession) -> bool:
    """Whether a mesocycle is set up; without one the recap's Setup links to it."""
    return await get_mesocycle_context(session, USER_ID) is not None


async def _plan_generation_failing() -> bool:
    """Whether the last weekly-plan run failed: the recap's Setup links to the job log."""
    async with async_session() as session:
        last = await session.scalar(
            select(JobRun)
            .where(JobRun.job_name == "weekly_plan")
            .order_by(JobRun.started_at.desc())
            .limit(1)
        )
    return last is not None and last.status == "failed"


async def _weekly_recap(today: date | None = None) -> None:
    engine = CoachingEngine()
    # The athlete's local day, as the briefing job uses (the server runs on UTC), or
    # the slot's day the tick ran it for.
    today = today or current_clock().today()
    last_monday = recap_week_start(today)

    async with async_session() as session:
        insight = await engine.generate_weekly_recap(session, USER_ID, last_monday)
        logger.info("Scheduler: weekly recap generated for week of %s", last_monday)

        if await _get_user_email_pref("email_weekly_recap"):
            content = json.loads(insight.content)
            # The code-rendered completion line (#217); best-effort like #196's numbers.
            adherence = await _or_none(
                "week completion",
                get_week_completion(session, USER_ID, last_monday, today=today),
            )
            # The Life context episodes touching the week (#232); None if unread.
            episodes = await _or_none(
                "life context episodes",
                episodes_between(session, USER_ID, last_monday, last_monday + timedelta(days=6)),
            )
            # What the cause quick replies (#237) need; best-effort, None if unread.
            health_days_missing = await _or_none(
                "the week's health data", _health_days_missing(last_monday, today)
            )
            garmin_auth_failed = await _or_none("the last Garmin sync", _garmin_login_failing())
            # The code-rendered blocks of the v5 recap (#242); best-effort, None if unread.
            health_week = await _or_none("the week's health snapshots", _week_health(last_monday))
            gym_sets = await _or_none(
                "the week's gym log", get_gym_details_for_week(session, USER_ID, last_monday)
            )
            strength_minutes = await _or_none(
                "strength minutes", load_strength_minutes(session, USER_ID, last_monday)
            )
            has_mesocycle = await _or_none("the mesocycle", _has_mesocycle(session))
            plan_failed = await _or_none("the last weekly plan run", _plan_generation_failing())
            _deliver(
                partial(
                    send_weekly_recap,
                    content,
                    week_start=str(last_monday),
                    adherence=adherence,
                    episodes=episodes,
                    today=today,
                    health_days_missing=health_days_missing,
                    garmin_auth_failed=bool(garmin_auth_failed),
                    health_week=health_week,
                    gym_sets=gym_sets,
                    strength_minutes=strength_minutes,
                    has_mesocycle=has_mesocycle,
                    plan_failed=bool(plan_failed),
                    insight_id=insight.id,
                ),
                "weekly recap",
            )


def job_post_workout_analysis(day: date | None = None) -> None:
    """Analyze recent activities that don't have a post-workout insight yet.

    Runs after Garmin sync. Finds activities from the last 2 days without
    an existing CoachingInsight, generates analysis for each, and sends email.
    """
    logger.info("Scheduler: starting post-workout analysis scan")
    _run_recorded_job("post_workout_analysis", _post_workout_analysis(), day)


async def _post_workout_analysis() -> None:
    """The catch-up scan: settled activities from the last 2 days with no analysis yet.

    The Garmin sync dispatches ``CanonicalActivitySettled`` to the same handler as it
    happens; this scan covers what no handler delivered (a failed handler, an activity settled
    by a manual import) since nothing redelivers before the broker exists (ADR 0002). An
    unsettled activity is not analysed: final coaching waits for the settled state.
    """
    engine = CoachingEngine()
    since = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    since = since - timedelta(days=2)

    async with async_session() as session:
        athlete_id = await athlete_id_for(session, USER_ID)
        settled = await health.list_settled_activities_since(athlete_id, since)
        existing_ids = set(
            (
                await session.execute(
                    select(CoachingInsight.activity_external_id).where(
                        CoachingInsight.user_id == USER_ID,
                        CoachingInsight.insight_type == "post_workout",
                        CoachingInsight.activity_external_id.isnot(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        activities = [a for a in settled if a["external_id"] not in existing_ids]

        if not activities:
            raise PipelineSkip("no new activities to analyse")

        logger.info("Scheduler: found %d activities to analyze", len(activities))
        send_email = await _get_user_email_pref("email_post_workout")

        analysed = 0
        skipped = 0
        failures: list[str] = []

        for activity in activities:
            external_id = activity["external_id"]
            # Per-activity resilience: one activity's skip or failure must not
            # abort the batch. A whole-batch skip (no activities) is raised above.
            try:
                insight = await engine.generate_post_workout_analysis(session, USER_ID, external_id)
                logger.info(
                    "Scheduler: post-workout analysis generated for activity %s (%s)",
                    external_id,
                    activity["title"],
                )

                if send_email:
                    content = json.loads(insight.content)
                    views = await _post_workout_week_and_life(activity)
                    # A rejected send lands in ``failures`` below, like any other
                    # per-activity failure, so one undelivered email neither
                    # aborts the batch nor passes as delivered.
                    _deliver(
                        partial(
                            send_post_workout,
                            content,
                            activity["title"],
                            insight_id=insight.id,
                            **views,
                        ),
                        f"post-workout activity {external_id}",
                    )
                # Tallied last so an activity counts exactly once: a failure
                # anywhere above (including the email send) lands in ``failures``
                # instead, keeping the totals in the error message honest.
                analysed += 1
            except PipelineSkip as e:
                skipped += 1
                logger.info(
                    "Scheduler: post-workout analysis skipped for activity %s — %s",
                    external_id,
                    e,
                )
            except Exception as e:  # noqa: BLE001 - tallied, then reported once below
                failures.append(f"activity {external_id}: {e}")
                logger.exception(
                    "Scheduler: post-workout analysis failed for activity %s", external_id
                )

    _raise_post_workout_outcome(analysed, skipped, failures)


def _raise_post_workout_outcome(analysed: int, skipped: int, failures: list[str]) -> None:
    """Collapse the per-activity outcomes into the run's single outcome.

    Called once, after the whole batch, so the run records one coherent result
    rather than one per activity. The recording helper reads the outcome off
    this call: returning normally records ``success``, raising ``PipelineSkip``
    records ``skipped``, and raising anything else records ``failed`` with the
    message as the error detail.

    ``analysed`` counts activities that produced an insight, ``skipped`` those
    that already had one, and ``failures`` holds one message per activity that
    blew up. The empty-batch case never reaches here — it is raised as a skip
    before the loop.
    """
    total = analysed + skipped + len(failures)
    if failures:
        # A partial failure is still a failure: the run is the only durable
        # signal, so a nightly batch quietly losing one activity must not be
        # filed as a success.
        raise RuntimeError(f"{len(failures)} of {total} activities failed — " + "; ".join(failures))
    if analysed == 0:
        # Everything already had an insight — deliberate no-op, not work done.
        raise PipelineSkip(f"all {skipped} activities already analysed")
