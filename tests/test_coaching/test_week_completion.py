"""The pure week Completion core (#225): plain values in, no database."""

from datetime import date, timedelta
from typing import Any

from mycoach.coaching.life_context import Episode
from mycoach.coaching.week_completion import PlannedSessionInput, compute_week_completion
from mycoach.models.life_context import EpisodeKind, IllnessSeverity
from mycoach.models.plan import SessionIntent

WEEK = date(2026, 11, 2)  # Monday
AFTER_WEEK = WEEK + timedelta(days=7)


def _planned(id: int, day_of_week: int, sport: str, **overrides: Any) -> PlannedSessionInput:
    fields: dict[str, Any] = {
        "id": id,
        "day_of_week": day_of_week,
        "sport": sport,
        "title": f"{sport} {id}",
        "intent": None,
        "duration_minutes": None,
        "activity_external_id": None,
        "completed": False,
    }
    return PlannedSessionInput(**(fields | overrides))


def _fact(external_id: str, sport: str, day: date, **overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "external_id": external_id,
        "sport": sport,
        "title": sport.title(),
        "in_week": True,
        "start_date": day,
        "has_performed_sets": False,
        "duration_minutes": 45,
        "avg_hr": None,
        "max_hr": None,
        "zone_minutes": None,
        "training_effect_aerobic": None,
        "training_effect_anaerobic": None,
    }
    return fields | overrides


def _zones(*minutes: float) -> dict[int, float]:
    """Zone number (1..5) to minutes, as the Health-data API returns it."""
    return {i + 1: m for i, m in enumerate(minutes)}


def test_a_run_on_another_day_completes_the_planned_run_off_its_day() -> None:
    result = compute_week_completion(
        plan_id=7,
        plan_summary="Base week",
        planned=[_planned(1, 1, "running")],  # Tuesday
        facts=[_fact("run-thu", "running", WEEK + timedelta(days=3))],
        episodes=[],
        week_start=WEEK,
        today=AFTER_WEEK,
    )

    assert result["plan_id"] == 7
    assert result["plan_summary"] == "Base week"
    assert (result["completed_sessions"], result["total_sessions"]) == (1, 1)
    assert result["completion_pct"] == 100.0
    [run] = result["sessions"]
    assert run["status"] == "done"
    assert run["on_planned_day"] is False
    assert run["actual_day"] == "Thursday"
    assert run["done_by"] == "run-thu"
    assert result["extras"] == []


def test_padel_fills_the_sunday_aerobic_base_run_as_substituted() -> None:
    sunday = WEEK + timedelta(days=6)
    padel = _fact(
        "padel-sun",
        "padel",
        sunday,
        duration_minutes=101,
        avg_hr=118,
        max_hr=152,
        zone_minutes=_zones(38, 46, 13, 4, 0),
        training_effect_aerobic=2.7,
        training_effect_anaerobic=0.6,
    )

    result = compute_week_completion(
        plan_id=7,
        plan_summary=None,
        planned=[
            _planned(
                1,
                6,
                "running",
                title="Long easy run",
                intent=SessionIntent.AEROBIC_BASE.value,
                duration_minutes=90,
            )
        ],
        facts=[padel],
        episodes=[],
        week_start=WEEK,
        today=AFTER_WEEK,
    )

    assert (result["completed_sessions"], result["substituted_sessions"]) == (1, 1)
    [run] = result["sessions"]
    assert run["status"] == "substituted"
    assert run["completed"] is True
    assert run["done_by"] == "padel-sun"
    assert run["substitute"] == {
        "external_id": "padel-sun",
        "sport": "padel",
        "title": "Padel",
        "day": "Sunday",
        "intent": SessionIntent.AEROBIC_BASE.value,
        "duration_minutes": 101,
        "avg_hr": 118,
        "training_effect_aerobic": 2.7,
    }
    assert result["extras"] == []


def test_a_sick_day_excuses_its_own_session_out_of_the_denominator() -> None:
    wednesday = WEEK + timedelta(days=2)
    flu = Episode(
        id=1,
        kind=EpisodeKind.ILLNESS,
        started_on=wednesday,
        ended_on=wednesday,
        severity=IllnessSeverity.SICK,
    )

    result = compute_week_completion(
        plan_id=7,
        plan_summary=None,
        planned=[_planned(1, 0, "gym", completed=True), _planned(2, 2, "running")],
        facts=[],
        episodes=[flu],
        week_start=WEEK,
        today=AFTER_WEEK,
    )

    assert [s["status"] for s in result["sessions"]] == ["done", "excused_ill"]
    assert (result["completed_sessions"], result["total_sessions"]) == (1, 1)
    assert result["excused_sessions"] == 1
    assert result["excused_days"] == {"excused_ill": 1}
    assert result["completion_pct"] == 100.0
