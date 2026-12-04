"""Week Completion (ADR 0005): which of a week's planned sessions were done.

Pure: plain values in, a ``WeekCompletion`` out, no database and no health
calls (``context.get_week_completion`` loads the inputs). The passes run in
order, and each credits sessions the earlier ones left:

1. Linked: a session whose linked activity still fulfils it (the claim guard).
2. Ticked: a session ticked by hand with no linked activity.
3. Same sport: an in-week activity of the session's sport, on any day.
4. Substitution (#216): an activity that delivered the session's intent;
   on a travel day by the relaxed travel rules, as Adapted (travel) (#221).
5. Excusal (#220): a not-done session a life context episode excused.

Day is a soft preference throughout: same-day first, then day order. One
activity fills at most one session, so extras never inflate Completion.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal, TypedDict

from mycoach.coaching.life_context import Episode, ExcusedStatus, excusing_days, travel_on
from mycoach.coaching.substitution import (
    DEFAULT_RULES,
    TRAVEL_RULES,
    SubstitutionRules,
    can_substitute,
    classify_activity_intent,
)
from mycoach.localtime import WEEKDAY_NAMES
from mycoach.models.plan import PlannedSession

SessionStatus = (
    Literal["done", "substituted", "adapted_travel", "not_done", "not_done_travelling"]
    | ExcusedStatus
)

OWED_STATUSES: frozenset[str] = frozenset({"not_done", "not_done_travelling"})
"""Statuses of a session still owed this week (open in the briefing and the Logger)."""

ActivityFact = dict[str, Any]
"""One row of ``health.get_activity_facts``: ``external_id``, ``sport``, ``title``,
``in_week``, ``start_date``, ``has_performed_sets`` and the substitution metrics."""


class SubstituteActivity(TypedDict):
    """The unplanned activity that filled a leftover session by intent (#216)."""

    external_id: str
    sport: str
    title: str
    day: str  # its own weekday name, for the recap's "← Padel Sun" row (#232)
    # The classified intent it delivered (a SessionIntent value); None only when a
    # relaxed rule accepted an activity the classifier can't read.
    intent: str | None
    # Key metrics, for judging the stimulus delivered (#217).
    duration_minutes: int | None
    avg_hr: int | None
    training_effect_aerobic: float | None


class ExtraActivity(TypedDict):
    """An in-week activity that filled no planned session (#216)."""

    external_id: str
    sport: str
    title: str
    day: str
    duration_minutes: int | None
    intent: str | None  # classified intent; None when unclassifiable


class SessionCompletion(TypedDict):
    """One planned session of the week and whether it was done.

    ``completed`` is week-scoped (ADR 0005) and true for ``status`` "done",
    "substituted" and "adapted_travel" (#221: substituted under the relaxed travel
    rules on a travel day). "excused_ill" (#220) and "excused_travel" (a "no
    training possible" travel day) are not-done sessions an episode excused: out
    of the week's denominator. "not_done_travelling" is not done, planned on a
    travel day, and still in the denominator. ``actual_day`` names the day of the activity that
    completed it and ``on_planned_day`` says whether that was the planned day;
    both are ``None`` when no activity completed it (not done, or ticked by hand).
    On planned day is informational, never a penalty. ``substitute`` is set
    only when ``status`` is "substituted" or "adapted_travel". ``done_by`` is the
    external id of the activity that completed it (its substitute's included), so a
    post-workout email can say which session its activity did (#235); None when no
    activity completed it.
    """

    id: int
    day: str
    sport: str
    title: str
    intent: str | None
    completed: bool
    status: SessionStatus
    on_planned_day: bool | None
    actual_day: str | None
    substitute: SubstituteActivity | None
    done_by: str | None


class WeekCompletion(TypedDict):
    """How much of a week's plan was done (``compute_week_completion``).

    ``completed_sessions`` counts substituted sessions too; ``substituted_sessions``
    says how many of them were ("4/5 done · 1 substituted"), ``adapted_sessions``
    how many were adapted on a trip (#221). ``extras`` are the week's activities
    that filled no session.

    ``total_sessions`` is the denominator: the planned sessions minus the
    ``excused_sessions`` (#220), which life context episodes excused.
    ``excused_days`` counts the week's excusing days by the status they give
    (``{"excused_ill": 3}``), however many sessions they found to excuse.
    """

    plan_id: int
    plan_summary: str | None
    total_sessions: int
    completed_sessions: int
    substituted_sessions: int
    adapted_sessions: int
    excused_sessions: int
    excused_days: dict[str, int]
    completion_pct: float
    sessions: list[SessionCompletion]
    extras: list[ExtraActivity]


@dataclass(frozen=True)
class PlannedSessionInput:
    """What Completion reads of a planned session. ``completed`` is the manual tick."""

    id: int
    day_of_week: int
    sport: str
    title: str
    intent: str | None
    duration_minutes: int | None
    activity_external_id: str | None
    completed: bool

    @classmethod
    def from_row(cls, row: PlannedSession) -> "PlannedSessionInput":
        return cls(
            id=row.id,
            day_of_week=row.day_of_week,
            sport=row.sport,
            title=row.title,
            intent=row.intent,
            duration_minutes=row.duration_minutes,
            activity_external_id=row.activity_external_id,
            completed=row.completed,
        )


@dataclass
class _Credits:
    """What the passes have credited so far.

    ``done_on`` and ``done_by`` hold the day and external id of the activity
    that completed a session; a ticked session is done with neither.
    ``consumed`` holds the activities that completed a session.
    """

    done: set[int] = field(default_factory=set)
    done_on: dict[int, date] = field(default_factory=dict)
    done_by: dict[int, str] = field(default_factory=dict)
    consumed: set[str] = field(default_factory=set)

    def credit(self, session_id: int, activity: ActivityFact) -> None:
        self.done.add(session_id)
        self.done_on[session_id] = activity["start_date"]
        self.done_by[session_id] = activity["external_id"]
        self.consumed.add(activity["external_id"])


def _planned_on(s: PlannedSessionInput, week_start: date) -> date:
    return week_start + timedelta(days=s.day_of_week)


def _intent_value(activity: ActivityFact) -> str | None:
    intent = classify_activity_intent(activity)
    return None if intent is None else intent.value


def _fulfils(activity: ActivityFact) -> bool:
    """Claim guard (#129): a gym activity with no performed sets never fulfils a
    prescription. Other sports count as before."""
    return activity["sport"] != "gym" or bool(activity["has_performed_sets"])


def _credit_linked(
    planned: Sequence[PlannedSessionInput], by_id: dict[str, ActivityFact]
) -> _Credits:
    """Pass 1: a session whose linked activity still fulfils it consumes exactly
    that activity, so it can't also fill a different session. A session whose
    link no longer fulfils it is left: its activity returns to the pool."""
    credits = _Credits()
    for s in planned:
        if s.activity_external_id is None:
            continue
        fact = by_id.get(s.activity_external_id)
        if fact is not None and fact["external_id"] not in credits.consumed and _fulfils(fact):
            credits.credit(s.id, fact)
    return credits


def _credit_ticks(planned: Sequence[PlannedSessionInput], credits: _Credits) -> None:
    """Pass 2: manual completes, no linked activity, nothing consumed."""
    for s in planned:
        if s.completed and s.activity_external_id is None:
            credits.done.add(s.id)


def _fill(
    planned: Sequence[PlannedSessionInput],
    pool: list[ActivityFact],
    accepts: Callable[[PlannedSessionInput, ActivityFact], bool],
    week_start: date,
    credits: _Credits,
) -> dict[int, ActivityFact]:
    """Fill leftover sessions from ``pool``, one activity each; returns session id ->
    activity. Day is a soft preference: activities on a session's own day go to
    it first, then the rest fill leftover sessions in day order. What is left
    stays in ``pool``, sorted by day."""
    pool.sort(key=lambda a: (a["start_date"], a["external_id"]))
    filled: dict[int, ActivityFact] = {}
    for same_day_only in (True, False):
        for s in planned:
            if s.id in credits.done:
                continue
            match = next(
                (
                    a
                    for a in pool
                    if (not same_day_only or a["start_date"] == _planned_on(s, week_start))
                    and accepts(s, a)
                ),
                None,
            )
            if match is not None:
                pool.remove(match)
                credits.credit(s.id, match)
                filled[s.id] = match
    return filled


def _fill_same_sport(
    planned: Sequence[PlannedSessionInput],
    in_week: Sequence[ActivityFact],
    week_start: date,
    credits: _Credits,
) -> None:
    """Pass 3: match remaining eligible activities to leftover sessions by sport
    within the week, not by day (ADR 0005): a session done on another day was
    still done.

    Unlinked Logger activities feed the pool too (#214, revisiting #146): not
    picking the plan in the Logger says the athlete didn't follow the
    prescription to the set, not that the session wasn't done. Set-level
    adherence scores still need the explicit link (``plan_linking``).
    """
    pool = [a for a in in_week if a["external_id"] not in credits.consumed and _fulfils(a)]
    _fill(planned, pool, lambda s, a: a["sport"] == s.sport, week_start, credits)


def _fill_substitutes(
    planned: Sequence[PlannedSessionInput],
    in_week: Sequence[ActivityFact],
    travelling: Callable[[date], bool],
    week_start: date,
    credits: _Credits,
) -> tuple[dict[int, ActivityFact], list[ActivityFact]]:
    """Pass 4 (#216): a leftover session with an intent can be filled by an
    unplanned activity that delivered that intent and enough of its volume.

    The pool is every in-week activity not yet credited; the claim guard is a
    same-sport rule, and an empty gym session never classifies as strength
    anyway. An activity's own day picks its rules: on a travel day (#221)
    ``TRAVEL_RULES``, else ``DEFAULT_RULES``, whatever day the session was
    planned on. Returns the substitutes by session id and the activities left
    over: the week's extras, in day order.
    """

    def rules_for(activity: ActivityFact) -> SubstitutionRules:
        return TRAVEL_RULES if travelling(activity["start_date"]) else DEFAULT_RULES

    pool = [a for a in in_week if a["external_id"] not in credits.consumed]
    substituted = _fill(
        planned,
        pool,
        lambda s, a: can_substitute(a, s.intent, s.duration_minutes, rules_for(a)),
        week_start,
        credits,
    )
    return substituted, pool


def _excuse(
    planned: Sequence[PlannedSessionInput],
    excusing: dict[date, ExcusedStatus],
    week_start: date,
    done: set[int],
) -> dict[int, ExcusedStatus]:
    """Pass 5 (#220): excusing days excuse leftover sessions, after every way of
    being done, so a session done while ill is done, never excused.

    Each excusing day excuses at most one not-done session: its own day's first,
    else the earliest one planned on or before it (owed work it kept the athlete
    from), never a later one.
    """
    excused: dict[int, ExcusedStatus] = {}

    def first_open(day: date, *, or_earlier: bool) -> PlannedSessionInput | None:
        """The first not-done, not-excused session planned on ``day`` (or before it)."""
        for s in planned:
            if s.id in done or s.id in excused:
                continue
            planned_day = _planned_on(s, week_start)
            if planned_day == day or (or_earlier and planned_day < day):
                return s
        return None

    leftover_days: list[tuple[date, ExcusedStatus]] = []
    for day, status in excusing.items():
        own = first_open(day, or_earlier=False)
        if own is not None:
            excused[own.id] = status
        else:
            leftover_days.append((day, status))
    for day, status in leftover_days:
        other = first_open(day, or_earlier=True)
        if other is not None:
            excused[other.id] = status
    return excused


def _substitute_row(activity: ActivityFact) -> SubstituteActivity:
    return {
        "external_id": activity["external_id"],
        "sport": activity["sport"],
        "title": activity["title"],
        "day": WEEKDAY_NAMES[activity["start_date"].weekday()],
        "intent": _intent_value(activity),
        "duration_minutes": activity["duration_minutes"],
        "avg_hr": activity["avg_hr"],
        "training_effect_aerobic": activity["training_effect_aerobic"],
    }


def _extra_row(activity: ActivityFact) -> ExtraActivity:
    return {
        "external_id": activity["external_id"],
        "sport": activity["sport"],
        "title": activity["title"],
        "day": WEEKDAY_NAMES[activity["start_date"].weekday()],
        "duration_minutes": activity["duration_minutes"],
        "intent": _intent_value(activity),
    }


def _session_row(
    s: PlannedSessionInput,
    status: SessionStatus,
    credits: _Credits,
    substitute: ActivityFact | None,
    week_start: date,
) -> SessionCompletion:
    actual = credits.done_on.get(s.id)
    return {
        "id": s.id,
        "day": WEEKDAY_NAMES[s.day_of_week],
        "sport": s.sport,
        "title": s.title,
        "intent": s.intent,
        "completed": s.id in credits.done,
        "status": status,
        "on_planned_day": None if actual is None else actual == _planned_on(s, week_start),
        "actual_day": None if actual is None else WEEKDAY_NAMES[actual.weekday()],
        "substitute": None if substitute is None else _substitute_row(substitute),
        "done_by": credits.done_by.get(s.id),
    }


def _status_of(
    s: PlannedSessionInput,
    credits: _Credits,
    substitute: ActivityFact | None,
    excused: dict[int, ExcusedStatus],
    travelling: Callable[[date], bool],
    week_start: date,
) -> SessionStatus:
    if substitute is not None:
        return "adapted_travel" if travelling(substitute["start_date"]) else "substituted"
    if s.id in credits.done:
        return "done"
    if s.id in excused:
        return excused[s.id]
    if travelling(_planned_on(s, week_start)):
        return "not_done_travelling"
    return "not_done"


def compute_week_completion(
    *,
    plan_id: int,
    plan_summary: str | None,
    planned: Sequence[PlannedSessionInput],
    facts: Sequence[ActivityFact],
    episodes: Sequence[Episode],
    week_start: date,
    today: date,
) -> WeekCompletion:
    """The week's Completion of ``planned`` (in planned-day order).

    ``facts`` are the week's activity facts plus any linked from outside it
    (``in_week`` false), ``episodes`` the life context episodes touching the
    week. ``today`` is the athlete's local day: it bounds an open episode, which
    covers days up to today, never the future.
    """

    def travelling(day: date) -> bool:
        return travel_on(episodes, day, today=today) is not None

    in_week = [f for f in facts if f["in_week"]]
    credits = _credit_linked(planned, {f["external_id"]: f for f in facts})
    _credit_ticks(planned, credits)
    _fill_same_sport(planned, in_week, week_start, credits)
    substituted, leftover = _fill_substitutes(planned, in_week, travelling, week_start, credits)
    excusing = excusing_days(episodes, week_start, today=today)
    excused = _excuse(planned, excusing, week_start, credits.done)

    sessions = [
        _session_row(
            s,
            _status_of(s, credits, substituted.get(s.id), excused, travelling, week_start),
            credits,
            substituted.get(s.id),
            week_start,
        )
        for s in planned
    ]
    total = len(planned) - len(excused)
    completed = sum(1 for s in sessions if s["completed"])
    excused_days: dict[str, int] = {}
    for status in excusing.values():
        excused_days[status] = excused_days.get(status, 0) + 1
    return {
        "plan_id": plan_id,
        "plan_summary": plan_summary,
        "total_sessions": total,
        "completed_sessions": completed,
        "substituted_sessions": sum(1 for s in sessions if s["status"] == "substituted"),
        "adapted_sessions": sum(1 for s in sessions if s["status"] == "adapted_travel"),
        "excused_sessions": len(excused),
        "excused_days": excused_days,
        "completion_pct": round(completed / total * 100, 1) if total > 0 else 0.0,
        "sessions": sessions,
        "extras": [_extra_row(a) for a in leftover],
    }
