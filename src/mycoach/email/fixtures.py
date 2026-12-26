"""A fixed fixture per email kind and state (#307): each email rendered the same way
every time, with no database, clock or LLM.

A fixture holds the arguments its ``render_<kind>`` takes (``inputs``), so it renders
through the real view builders and templates. Where the redesign mockups
(``docs/superpowers/specs/assets/2026-11-19-email-redesign/``) have sample data, the
fixture uses it: the briefing's Wed 18 Nov (01), the Tuesday pool swim (02), the week
of 16 Nov (03), the week of 2 Nov (04) and the empty week of 9 Nov (05). The mockups are
a record of the original design, not the spec (#295); the spec is the content contract
(``content_contract.toml``), the design tokens and the component gallery.

Find a fixture by name with ``fixture(kind, state)``; ``FIXTURES`` lists them all.
``python -m mycoach.tools.render_emails`` writes every one to the outbox.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from types import MappingProxyType
from typing import Any

from mycoach.coaching.body import BodySummary, WaistSummary, WeightSummary
from mycoach.coaching.resting_hr import summarize_resting_hr
from mycoach.coaching.sleep_regularity import summarize_sleep_regularity
from mycoach.coaching.steps import summarize_steps
from mycoach.coaching.strength_minutes import StrengthMinutesSummary, StrengthWeek
from mycoach.coaching.vitals import Night
from mycoach.coaching.vitals_check import VitalsCheck, check_vitals
from mycoach.coaching.vo2max import summarize_vo2max
from mycoach.coaching.zone2 import summarize_zone2
from mycoach.config import Settings
from mycoach.email import sender
from mycoach.email.sender import RenderedEmail

__all__ = [
    "DEFAULT_STATE",
    "FIXTURES",
    "FIXTURE_SETTINGS",
    "EmailFixture",
    "fixture",
]

DEFAULT_STATE = "default"

FIXTURE_SETTINGS = Settings.model_construct(
    env="dev-safe",
    timezone="Europe/London",
    app_base_url="https://mycoach.example",
    email_from="coach@mycoach.example",
    email_to="athlete@mycoach.example",
)
"""Built without reading the environment or ``.env``, so a render is the same on
every machine; dev-safe, so nothing rendered from it could reach a real service."""

_RENDERERS: Mapping[str, Callable[..., RenderedEmail]] = {
    "daily_briefing": sender.render_daily_briefing,
    "post_workout": sender.render_post_workout,
    "weekly_plan": sender.render_weekly_plan,
    "weekly_recap": sender.render_weekly_recap,
    "briefing_unavailable": sender.render_briefing_unavailable,
    "no_availability": sender.render_no_availability,
    "garmin_auth_failed": sender.render_garmin_auth_failed,
}


@dataclass(frozen=True)
class EmailFixture:
    """One email kind in one state: ``inputs`` are its ``render_<kind>`` arguments."""

    kind: str
    state: str
    inputs: Mapping[str, Any]
    description: str = ""

    @property
    def name(self) -> str:
        """``weekly_recap--nothing_logged``: the outbox file's stem."""
        return f"{self.kind}--{self.state}"

    def render(self, settings: Settings = FIXTURE_SETTINGS) -> RenderedEmail:
        """The email, rendered from the fixture by the real ``render_<kind>``. Its
        ``context`` is the template context, for rendering one component at a time."""
        return _RENDERERS[self.kind](**self.inputs, settings=settings)


# --- Shared sample data ---------------------------------------------------------------


def _days(last: date, count: int) -> list[date]:
    """``count`` days ending on ``last``, oldest first."""
    return [last - timedelta(days=count - 1 - i) for i in range(count)]


def _zone_minutes(*minutes: float) -> dict[int, float]:
    return {zone: m for zone, m in enumerate(minutes, start=1)}


# --- Daily briefing: Wed 18 Nov (01 artboard) -----------------------------------------

_BRIEFING_DAY = date(2026, 11, 18)
_YESTERDAY = _BRIEFING_DAY - timedelta(days=1)

_OPEN_THIS_WEEK: dict[str, Any] = {
    "sessions": [
        {
            "id": 11,
            "day": "Monday",
            "day_of_week": 0,
            "status": "overdue",
            "sport": "gym",
            "track": "gym",
            "title": "Squat Day",
            "intent": "strength",
            "duration_minutes": 75,
            "details": None,
            "notes": None,
        },
        {
            "id": 14,
            "day": "Thursday",
            "day_of_week": 3,
            "status": "upcoming",
            "sport": "swimming",
            "track": "cardio",
            "title": "Threshold intervals swim",
            "intent": "threshold",
            "duration_minutes": 45,
            "details": None,
            "notes": None,
        },
        {
            "id": 15,
            "day": "Friday",
            "day_of_week": 4,
            "status": "upcoming",
            "sport": "gym",
            "track": "gym",
            "title": "Deadlift",
            "intent": "strength",
            "duration_minutes": 65,
            "details": None,
            "notes": None,
        },
        {
            "id": 16,
            "day": "Sunday",
            "day_of_week": 6,
            "status": "upcoming",
            "sport": "running",
            "track": "cardio",
            "title": "Easy aerobic run",
            "intent": "aerobic_base",
            "duration_minutes": 40,
            "details": None,
            "notes": None,
        },
    ],
    "days_remaining": 5,
}

_BRIEFING_NOTES: dict[str, Any] = {
    "readiness": "go_hard",
    "headline": {
        "tone": "good",
        "summary": (
            "Nothing planned for today and you're fresh: a good day for Squat Day, "
            "still open from Monday."
        ),
    },
    "options": [
        {
            "open_session_id": 11,
            "title": None,
            "steps": ["Last working weights, RPE 7–8", "Log every load"],
            "why": "Fresh legs today, and Thursday keeps its swim.",
            "recommended": True,
        },
        {
            "open_session_id": 14,
            "title": None,
            "steps": ["8×100 at RPE 6, 20 s rest"],
            "why": "If you would rather swim today; then lift on Thursday.",
            "recommended": False,
        },
    ],
    "guardrail": {"when": "HRV 7-day avg below range or RHR > 45", "then": "Easy swim instead"},
    "sleep_note": "Best REM in 3 days. Awake 1 min.",
    "tonight": [
        {"tone": "neutral", "text": "Bed 22:00–22:30"},
        {"tone": "neutral", "text": "Screens off 60 min before bed"},
        {"tone": "good", "text": "Protein + carbs after the session"},
    ],
    "key_metrics": {"sleep_score": 97, "resting_hr": 43},
    "analysis_md": "## Today\nFully recovered: go hard.",
}

_LAST_NIGHT: dict[str, Any] = {
    "sleep_score": 97,
    "sleep_duration_minutes": 543,
    "sleep_deep_minutes": 133,
    "sleep_rem_minutes": 156,
    "sleep_light_minutes": 253,
    "sleep_awake_minutes": 1,
    "resting_hr": 43,
    "hrv_7day_avg": 74,
    "hrv_last_night_ms": 78,
    "hrv_baseline_low": 68,
    "hrv_baseline_high": 84,
    "hrv_status_text": "BALANCED",
}

_STEPS = summarize_steps(
    [
        {"date": day.isoformat(), "steps": steps}
        for day, steps in zip(
            _days(_YESTERDAY, 14),
            [8_200, 9_400, 11_800, 7_600, 10_300, 12_900, 6_400]
            + [9_100, 10_800, 12_300, 8_700, 11_200, 13_400, 9_900],
            strict=True,
        )
    ],
    target=10_000,
)

_RESTING_HR = summarize_resting_hr(
    [
        {"date": day.isoformat(), "resting_hr": bpm}
        for day, bpm in zip(
            _days(_YESTERDAY, 14),
            [46, 45, 46, 47, 45, 44, 45, 44, 44, 43, 44, 43, 42, 43],
            strict=True,
        )
    ],
    today=43,
)

_VO2MAX = summarize_vo2max(
    [
        {"date": day.isoformat(), "vo2_max": (49.0 + (i // 7) * 0.3) if i % 3 == 0 else None}
        for i, day in enumerate(_days(_YESTERDAY, 56))
    ]
)

_SLEEP_REGULARITY = summarize_sleep_regularity(
    [
        {"date": day.isoformat(), "bed_time": None, "wake_time": wake}
        for day, wake in zip(
            _days(_BRIEFING_DAY, 7),
            ["06:20", "06:35", "06:10", "06:40", "06:25", "06:30", "06:15"],
            strict=True,
        )
    ]
)

_ZONE2 = summarize_zone2(
    this_week=[
        {"start_time": "2026-11-17 07:00:00", "zone_minutes": _zone_minutes(5.6, 17.3, 8.0)},
    ],
    last_week=[
        {"start_time": "2026-11-10 07:00:00", "zone_minutes": _zone_minutes(6, 32, 4)},
        {"start_time": "2026-11-15 09:00:00", "zone_minutes": _zone_minutes(4, 41, 2)},
    ],
    today=_BRIEFING_DAY,
    target=150,
)

_BODY = BodySummary(
    weight=WeightSummary(
        latest_kg=78.4,
        measured_on=date(2026, 11, 16),
        days_ago=2,
        when="Mon",
        trend_kg=78.6,
        rate_kg_per_week=-0.2,
    ),
    waist=WaistSummary(
        latest_cm=84.5,
        measured_on=date(2026, 11, 2),
        days_ago=16,
        when="2 Nov",
        ratio=0.47,
        change_cm=-2.5,
    ),
)

_USUAL_NIGHTS = [
    Night(
        day=day,
        resting_hr=43,
        hrv_ms=78,
        hrv_low_upper=62,
        breathing=13.0 + day.toordinal() % 2,
    )
    for day in _days(_BRIEFING_DAY, 42)
]


def _vitals(**last_night: Any) -> VitalsCheck | None:
    """The Vitals check after six usual weeks, with last night's readings changed."""
    nights = [*_USUAL_NIGHTS[:-1], replace(_USUAL_NIGHTS[-1], **last_night)]
    return check_vitals(nights, _BRIEFING_DAY)


_OFF_NIGHT = _LAST_NIGHT | {
    "sleep_score": 71,
    "resting_hr": 50,
    "hrv_7day_avg": 69,
    "hrv_last_night_ms": 55,
}
_OFF_RESTING_HR = replace(_RESTING_HR, today=50, elevated=True)
_EASY_DAY_NOTES = _BRIEFING_NOTES | {
    "readiness": "active_recovery",
    "headline": {
        "tone": "watch",
        "summary": "Last night was unlike your usual ones, so keep today light.",
    },
    "options": [
        {
            "open_session_id": None,
            "title": "Easy walk",
            "steps": ["30 min, conversational pace"],
            "why": "Keeps you moving while last night's signals settle.",
            "recommended": True,
        }
    ],
    "sleep_note": "A lighter night than your usual.",
}

_DAILY_BRIEFING = EmailFixture(
    "daily_briefing",
    DEFAULT_STATE,
    {
        "content": _BRIEFING_NOTES,
        "hrv": _LAST_NIGHT,
        "steps": _STEPS,
        "resting_hr": _RESTING_HR,
        "vo2max": _VO2MAX,
        "sleep_regularity": _SLEEP_REGULARITY,
        "zone2": _ZONE2,
        "vitals": _vitals(),
        "body": _BODY,
        "open_this_week": _OPEN_THIS_WEEK,
        "insight_id": 501,
    },
    "Go hard: two options from Open this week, every code block filled.",
)


def _vitals_state(state: str, about: str, **changes: Any) -> EmailFixture:
    return EmailFixture("daily_briefing", state, {**_DAILY_BRIEFING.inputs, **changes}, about)


_BRIEFING_VITALS_ASKING = _vitals_state(
    "vitals_asking",
    "Resting HR, HRV and breathing rate off: the Vitals check asks, at the top.",
    content=_EASY_DAY_NOTES,
    hrv=_OFF_NIGHT,
    resting_hr=_OFF_RESTING_HR,
    vitals=_vitals(resting_hr=50, hrv_ms=55, breathing=16.0),
)
_BRIEFING_VITALS_ONE_OFF = _vitals_state(
    "vitals_one_off",
    "Breathing rate alone is off: marked in Last night, no question.",
    vitals=_vitals(breathing=16.0),
)
_BRIEFING_VITALS_MISSING = _vitals_state(
    "vitals_missing",
    "No breathing reading: the block says how many vitals were read.",
    vitals=_vitals(breathing=None),
)


# --- Post-workout: the Tuesday pool swim (02 artboard) --------------------------------

_SWIM: dict[str, Any] = {
    "external_id": "g-swim-1117",
    "title": "Pool swim",
    "sport": "swimming",
    "start_time": "2026-11-17 07:00:00",
    "distance_meters": 1500.0,
    "moving_duration_seconds": 2174.0,
    "duration_minutes": 40.0,
    "avg_swolf": 51.0,
    "avg_strokes_per_length": 15.1,
    "training_effect_aerobic": 2.4,
    "epoc": 46.0,
    "zone_minutes": _zone_minutes(5.6, 17.3, 8.0, 0, 0),
    "sources": ["garmin"],
}

_LAST_SWIM: dict[str, Any] = {
    "external_id": "g-swim-1105",
    "sport": "swimming",
    "start_time": "2026-11-05 07:00:00",
    "distance_meters": 1500.0,
    "moving_duration_seconds": 2265.0,
    "avg_swolf": 54.0,
    "avg_strokes_per_length": 16.3,
}

_SWIM_PLAN: dict[str, Any] = {
    "title": "Aerobic base swim + technique",
    "sport": "swimming",
    "duration_minutes": 45,
    "details": {"distance_km": 2},
    "intent": "aerobic_base",
}

_WEEK_OF_16_NOV: dict[str, Any] = {
    "plan_id": 43,
    "plan_summary": "One quality day: Thursday's threshold swim.",
    "total_sessions": 5,
    "completed_sessions": 1,
    "substituted_sessions": 0,
    "adapted_sessions": 0,
    "excused_sessions": 0,
    "excused_days": {},
    "completion_pct": 20.0,
    "sessions": [
        {
            "id": 12,
            "day": "Tuesday",
            "sport": "swimming",
            "title": "Aerobic base swim + technique",
            "intent": "aerobic_base",
            "completed": True,
            "status": "done",
            "on_planned_day": True,
            "actual_day": "Tuesday",
            "substitute": None,
            "done_by": "g-swim-1117",
        },
    ],
    "extras": [],
}

_POST_WORKOUT_NOTES: dict[str, Any] = {
    "headline": {
        "tone": "watch",
        "verdict": "Solid, but short",
        "summary": (
            "Steady aerobic swim with efficient technique. You stopped at 1500 of 2000 m "
            "and the main set drifted into Z3."
        ),
    },
    "actions": [
        {
            "do": "Swim the full 2000 m. Keep the main set intact.",
            "why": "Distance flat at 1.1–1.6 km for 7 weeks.",
        },
        {"do": "Main set at RPE 4, HR in Z2.", "why": "8 min in Z3 today — 26% of the session."},
        {
            "do": "Take the full rest and log every 200 m split.",
            "why": "Splits set your CSS pace. Rest today: 166 s vs ~6 min planned.",
        },
    ],
    "zone_note": {
        "tone": "watch",
        "text": "8 min in Z3, above the keep-Z2 target. No Z4–5: intensity control was good.",
    },
    "trend_note": (
        "Efficiency is recovering after the 05 Nov dip. Distance has been flat for 7 weeks."
    ),
    "next_session": [
        {
            "phase": "warmup",
            "set": "300 + 4×50",
            "cue": "Easy, then build",
            "target": "RPE 3",
            "rest_s": 15,
        },
        {
            "phase": "drill",
            "set": "6×50",
            "cue": "Catch-up · fingertip drag · 6-kick",
            "target": "≤ 15 str/len",
            "rest_s": 20,
        },
        {
            "phase": "main",
            "set": "5×200",
            "cue": "Even splits ±2 s, record each",
            "target": "RPE 4–5 · Z2",
            "rest_s": 25,
        },
        {
            "phase": "pull",
            "set": "4×100",
            "cue": "Buoy, breathe every 3",
            "target": "RPE 4",
            "rest_s": 15,
        },
        {"phase": "cooldown", "set": "200", "cue": "Easy", "target": None, "rest_s": None},
    ],
    "guardrails": [{"when": "Short on time", "then": "Pull 2×100, keep the main set"}],
    "week_addition": "One extra easy Z2 swim, 1200–1500 m",
    "ready_in_hours": 24,
    "recovery": "Protein + carbs within 2 h · light shoulder mobility",
    "analysis_md": "## Pool swim\nSteady, but short.",
}

_POST_WORKOUT = EmailFixture(
    "post_workout",
    DEFAULT_STATE,
    {
        "content": _POST_WORKOUT_NOTES,
        "activity_title": "Pool swim",
        "activity": _SWIM,
        "planned": _SWIM_PLAN,
        "history": [_LAST_SWIM],
        "week": _WEEK_OF_16_NOV,
        "open_this_week": _OPEN_THIS_WEEK,
        "insight_id": 502,
    },
    "A swim short of its plan: stat grid, zone bar, trend and the next session.",
)


# --- Weekly plan: the week of 16 Nov (03 artboard) ------------------------------------


def _gym_day(day: str, title: str, minutes: int, focus: str, exercises: list[Any]) -> Any:
    return {
        "day_name": day,
        "title": title,
        "sport": "gym",
        "duration_minutes": minutes,
        "intent": "strength",
        "notes": focus,
        "details": {"exercises": exercises},
    }


def _exercise(name: str, sets: int, reps: str | int, rpe: int) -> dict[str, Any]:
    return {"name": name, "sets": sets, "reps": reps, "rpe": rpe}


def _block(
    phase: str, set_: str, cue: str | None, target: str | None, rest_s: int | None
) -> dict[str, Any]:
    return {"phase": phase, "set": set_, "cue": cue, "target": target, "rest_s": rest_s}


_PLAN_SESSIONS: list[dict[str, Any]] = [
    _gym_day(
        "Monday",
        "Squat Day",
        75,
        "Start at last working weights, RPE 7. Log every load — next week progresses from it.",
        [
            _exercise("Standing Calf Raise", 3, 10, 7),
            _exercise("Squat (Barbell)", 6, 5, 7),
            _exercise("Overhead Press (DB)", 6, 5, 7),
            _exercise("Bench Press (DB)", 2, "8-10", 7),
            _exercise("Face Pull", 3, "8-10", 7),
        ],
    ),
    {
        "day_name": "Tuesday",
        "title": "Aerobic base swim + technique",
        "sport": "swimming",
        "duration_minutes": 45,
        "intent": "aerobic_base",
        "notes": "Keep HR in Z2. Log 200 m splits — they set your CSS pace.",
        "details": {
            "blocks": [
                _block("warmup", "300 + 4×50", "Easy free, then build", "RPE 3", 15),
                _block("drill", "6×50", "Catch-up · fingertip drag", "High elbow", 20),
                _block("main", "5×200", "Free, even splits ±2 s", "RPE 4–5", 25),
                _block("pull", "4×100", "Buoy, breathe every 3", "RPE 4", 15),
                _block("cooldown", "200", "Easy, choice", None, None),
            ],
            "foot": "Total ~2000 m.",
        },
    },
    {
        "day_name": "Thursday",
        "title": "Threshold intervals swim",
        "sport": "swimming",
        "duration_minutes": 45,
        "intent": "threshold",
        "notes": "The only hard session. Stop the intervals if your stroke breaks down.",
        "details": {
            "blocks": [
                _block("warmup", "300 + 4×50", "Odd easy, even fast", "RPE 3", 15),
                _block("main", "8×100", "Steady-strong, even splits", "RPE 6 · ~CSS", 20),
                _block("kick", "4×50", "Board, easy", "RPE 3", 20),
                _block("cooldown", "200", "Back / free, easy", None, None),
            ],
            "foot": "Total ~2000 m.",
        },
    },
    _gym_day(
        "Friday",
        "Deadlift",
        65,
        "Cap RPE 7 and avoid grinding. Log every load.",
        [
            _exercise("Scapular Pull Up", 3, "8-10", 5),
            _exercise("Deadlift", 36, 5, 7),
            _exercise("Pull Up", 36, 5, 7),
            _exercise("Bulgarian Split Squat", 32, "8-10", 7),
            _exercise("Leg Raise", 3, 10, 7),
        ],
    ),
    {
        "day_name": "Sunday",
        "title": "Easy aerobic run",
        "sport": "running",
        "duration_minutes": 40,
        "intent": "aerobic_base",
        "notes": "Pace by HR, not time. Flat route.",
        "details": {
            "blocks": [
                _block("warmup", "5 min", "Brisk walk / jog", "Easy", None),
                _block("main", "30 min", "Conversational", "Z2 · RPE 3–4", None),
                _block("strides", "4×15 s", "Relaxed, in the last 5 min", "Smooth", None),
                _block("cooldown", "5 min", "Walk", None, None),
            ],
            "foot": "Distance by feel, est. 5–6 km.",
        },
    },
]

_WEEKLY_PLAN = EmailFixture(
    "weekly_plan",
    DEFAULT_STATE,
    {
        "summary": "Base block week 4.",
        "sessions": _PLAN_SESSIONS,
        "week_start": "2026-11-16",
        "availability_source": "default",
        "notes": {
            "focus": (
                "One quality day: Thursday's threshold swim. Everything else stays easy "
                "to rebuild aerobic base."
            ),
            "guardrails": [
                {
                    "when": "HRV < 68 ms or sleep < 80 on Thu",
                    "then": "Swap main set to 6×100 at RPE 5",
                },
                {"when": "HRV still unbalanced", "then": "Cap RPE 8 Mon, 7 Fri. No grinding."},
                {"when": "Legs heavy on Sunday", "then": "Skip the strides"},
            ],
            "goal_assessment": "On track for the aerobic base goal.",
        },
    },
    "Five sessions on the default schedule, with a routine error on Friday.",
)


# --- Weekly recap: the week of 2 Nov (04) and the empty week of 9 Nov (05) ------------

_RECAP_SESSIONS: list[dict[str, Any]] = [
    {
        "id": 1,
        "day": "Monday",
        "sport": "gym",
        "title": "Squat",
        "intent": "strength",
        "completed": True,
        "status": "done",
        "on_planned_day": False,
        "actual_day": "Wednesday",
        "substitute": None,
        "done_by": "g-gym-1104",
    },
    {
        "id": 2,
        "day": "Tuesday",
        "sport": "swimming",
        "title": "Swim 1.7 km",
        "intent": "aerobic_base",
        "completed": True,
        "status": "done",
        "on_planned_day": True,
        "actual_day": "Tuesday",
        "substitute": None,
        "done_by": "g-swim-1103",
    },
    {
        "id": 3,
        "day": "Thursday",
        "sport": "running",
        "title": "Intervals 6×3 min",
        "intent": "intervals",
        "completed": False,
        "status": "not_done",
        "on_planned_day": None,
        "actual_day": None,
        "substitute": None,
        "done_by": None,
    },
    {
        "id": 4,
        "day": "Friday",
        "sport": "gym",
        "title": "Deadlift",
        "intent": "strength",
        "completed": True,
        "status": "done",
        "on_planned_day": True,
        "actual_day": "Friday",
        "substitute": None,
        "done_by": "g-gym-1106",
    },
    {
        "id": 5,
        "day": "Sunday",
        "sport": "running",
        "title": "Long easy run",
        "intent": "aerobic_base",
        "completed": True,
        "status": "substituted",
        "on_planned_day": True,
        "actual_day": "Sunday",
        "substitute": {
            "external_id": "g-padel-1108",
            "sport": "padel",
            "title": "Padel",
            "day": "Sunday",
            "intent": "aerobic_base",
            "duration_minutes": 101,
            "avg_hr": 118,
            "training_effect_aerobic": 2.7,
        },
        "done_by": "g-padel-1108",
    },
]

_WEEK_OF_2_NOV: dict[str, Any] = {
    "plan_id": 41,
    "plan_summary": "Base block week 2: two lifts, a swim, intervals and a long run.",
    "total_sessions": 5,
    "completed_sessions": 4,
    "substituted_sessions": 1,
    "adapted_sessions": 0,
    "excused_sessions": 0,
    "excused_days": {},
    "completion_pct": 80.0,
    "sessions": _RECAP_SESSIONS,
    "extras": [
        {
            "external_id": "g-walk-1107",
            "sport": "walking",
            "title": "Walk",
            "day": "Saturday",
            "duration_minutes": 45,
            "intent": "recovery",
        }
    ],
}

_RECAP_NOTES: dict[str, Any] = {
    "headline": {
        "tone": "good",
        "summary": (
            "Both lifts and the swim are in, and Sunday's padel delivered the long run's "
            "aerobic base."
        ),
    },
    "actions": [
        {
            "do": "Keep one intervals session in the week.",
            "why": "It was the only high-intensity work planned; the block has none without it.",
        },
        {"do": "Swim the full 1.7 km.", "why": "1325 m swum — done, but 22% short on volume."},
        {
            "do": "Protect sleep before the hard days.",
            "why": "Sleep score 64 on Thu, the lowest of the week.",
        },
    ],
    "guardrail": {"when": "Resting HR up 5 bpm", "then": "Swap intervals for easy Z2"},
    "session_notes": [{"session_id": 2, "text": "1325 m · volume note, still done"}],
    "recovery_note": "Thursday's night was the low point; sleep was back to 81 by Sunday.",
    "lift_notes": [{"exercise_id": "D04AC939", "tone": "neutral", "trend": "No history yet"}],
    "load_note": "Mostly low aerobic work; the anaerobic side is thin.",
    "block_suggestion": "Start a 4-week strength block before the swim focus.",
    "analysis_md": "## Week of 2 Nov\nFour of five done.",
}

_RECAP_HEALTH_WEEK: list[dict[str, Any]] = [
    {
        "snapshot_date": "2026-11-08",
        "resting_hr": 52,
        "sleep_score": 81,
        "load_focus": json.dumps(
            {
                "aerobic_low": 412.4,
                "aerobic_high": 230.0,
                "anaerobic": 18.6,
                "feedback": None,
                "aerobic_low_target_min": 300,
                "aerobic_low_target_max": 600,
            }
        ),
    },
    {"snapshot_date": "2026-11-05", "resting_hr": 55, "sleep_score": 64},
    {"snapshot_date": "2026-11-03", "sleep_score": 72},
]


def _gym_set(
    day: str, exercise_id: str, title: str, index: int, kg: float, reps: int, rpe: float | None
) -> dict[str, Any]:
    return {
        "session_date": day,
        "exercise_id": exercise_id,
        "exercise_title": title,
        "set_index": index,
        "set_type": "normal",
        "weight_kg": kg,
        "reps": reps,
        "rpe": rpe,
    }


_RECAP_GYM_SETS: list[dict[str, Any]] = [
    _gym_set("2026-11-04", "D04AC939", "Barbell Squat", 1, 100.0, 5, 8),
    _gym_set("2026-11-04", "D04AC939", "Barbell Squat", 2, 95.0, 8, 8),
    _gym_set("2026-11-06", "C6272009", "Barbell Deadlift", 1, 140.0, 5, 8),
]

_STRENGTH_MINUTES = StrengthMinutesSummary(
    weeks=(
        StrengthWeek(date(2026, 10, 12), 60, 2, 0),
        StrengthWeek(date(2026, 10, 19), 72, 2, 0),
        StrengthWeek(date(2026, 10, 26), 66, 2, 0),
        StrengthWeek(date(2026, 11, 2), 74, 2, 0),
    ),
    excused=False,
)

_WEEKLY_RECAP = EmailFixture(
    "weekly_recap",
    DEFAULT_STATE,
    {
        "content": _RECAP_NOTES,
        "week_start": "2026-11-02",
        "adherence": _WEEK_OF_2_NOV,
        "episodes": [],
        "today": date(2026, 11, 9),
        "health_days_missing": 0,
        "health_week": _RECAP_HEALTH_WEEK,
        "gym_sets": _RECAP_GYM_SETS,
        "strength_minutes": _STRENGTH_MINUTES,
        "has_mesocycle": False,
        "insight_id": 503,
    },
    "4/5 done with a substitute, an extra, recovery, lifts, load and setup.",
)

_NOTHING_DONE = [
    dict(
        row,
        completed=False,
        status="not_done",
        on_planned_day=None,
        actual_day=None,
        substitute=None,
        done_by=None,
    )
    for row in _RECAP_SESSIONS
]

_WEEKLY_RECAP_NOTHING_LOGGED = EmailFixture(
    "weekly_recap",
    "nothing_logged",
    {
        "content": {
            "headline": {
                "tone": "neutral",
                "summary": (
                    "No activity, gym log or health data this week. Ease back in — nothing "
                    "needs making up."
                ),
            },
            "actions": [
                {
                    "do": "Restart at last loads, RPE ≤ 7.",
                    "why": "If you were ill, the ramp-back sets the load instead.",
                },
                {
                    "do": "Both swims and the Sunday run in Z2.",
                    "why": "Closes the low-aerobic gap Garmin flags.",
                },
                {
                    "do": "Sync the watch daily.",
                    "why": "Nothing after 8 Nov means the coach is guessing.",
                },
            ],
            "guardrail": None,
            "session_notes": [],
            "recovery_note": "No sleep or resting HR data this week.",
            "lift_notes": [],
            "load_note": "No training load this week.",
            "block_suggestion": None,
            "analysis_md": "## Week of 9 Nov\nNothing logged.",
        },
        "week_start": "2026-11-09",
        "adherence": _WEEK_OF_2_NOV
        | {
            "completed_sessions": 0,
            "substituted_sessions": 0,
            "completion_pct": 0.0,
            "sessions": _NOTHING_DONE,
            "extras": [],
        },
        "episodes": [],
        "today": date(2026, 11, 16),
        "health_days_missing": 7,
        "garmin_auth_failed": True,
        "health_week": [],
        "gym_sets": [],
        "has_mesocycle": True,
    },
    "0/5 done, no health data: the cause quick replies lead.",
)


# --- Status emails --------------------------------------------------------------------

_BRIEFING_UNAVAILABLE = EmailFixture(
    "briefing_unavailable",
    DEFAULT_STATE,
    {
        "day": "Wed 18 Nov",
        "failures": 0,
        "is_broken": False,
        "can_still_retry": True,
        "detail": "Garmin has no sleep or HRV for last night yet.",
        "steps": _STEPS,
        "hrv": _LAST_NIGHT,
        "resting_hr": _RESTING_HR,
        "body": _BODY,
        "vo2max": _VO2MAX,
    },
    "No recovery data yet this morning; the code blocks still go out.",
)

_NO_AVAILABILITY = EmailFixture(
    "no_availability",
    DEFAULT_STATE,
    {"week_start": "2026-11-23"},
    "No declared week and no standing schedule: no plan.",
)

_GARMIN_AUTH_FAILED = EmailFixture(
    "garmin_auth_failed",
    DEFAULT_STATE,
    {"reason": "429 Too Many Requests: Garmin is rate limiting logins"},
    "The sync could not log in to Garmin Connect.",
)


FIXTURES: tuple[EmailFixture, ...] = (
    _DAILY_BRIEFING,
    _BRIEFING_VITALS_ASKING,
    _BRIEFING_VITALS_ONE_OFF,
    _BRIEFING_VITALS_MISSING,
    _POST_WORKOUT,
    _WEEKLY_PLAN,
    _WEEKLY_RECAP,
    _WEEKLY_RECAP_NOTHING_LOGGED,
    _BRIEFING_UNAVAILABLE,
    _NO_AVAILABILITY,
    _GARMIN_AUTH_FAILED,
)
"""Every email kind and state, in the order the outbox and the gallery list them."""

_BY_NAME = MappingProxyType({(f.kind, f.state): f for f in FIXTURES})


def fixture(kind: str, state: str = DEFAULT_STATE) -> EmailFixture:
    """The fixture for ``kind`` (the template stem) in ``state``; KeyError names the
    ones there are."""
    try:
        return _BY_NAME[(kind, state)]
    except KeyError:
        known = ", ".join(f.name for f in FIXTURES)
        raise KeyError(f"No email fixture {kind}--{state}; there are: {known}") from None
