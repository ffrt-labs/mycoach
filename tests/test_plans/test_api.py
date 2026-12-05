"""Tests for plans API endpoints."""

import json
from datetime import date, datetime

from httpx import AsyncClient

from mycoach.clock import current_clock
from mycoach.models.activity import Activity, GymWorkoutDetail
from mycoach.models.availability import WeeklyAvailability
from mycoach.models.plan import PlannedSession, WeeklyPlan
from mycoach.models.user import User
from tests.conftest import test_session


async def _seed_user_availability_plan(session: object) -> tuple[int, int]:
    """Create user + availability + plan with sessions. Returns (user_id, plan_id)."""
    user = User(email="test@example.com", name="Test User", fitness_level="intermediate")
    session.add(user)  # type: ignore[union-attr]
    await session.commit()  # type: ignore[union-attr]
    await session.refresh(user)  # type: ignore[union-attr]

    week_start = date(2024, 6, 10)

    # Availability
    session.add(  # type: ignore[union-attr]
        WeeklyAvailability(
            user_id=user.id,
            week_start=week_start,
            day_of_week=0,
            sport="gym",
        )
    )

    # Plan
    plan = WeeklyPlan(
        user_id=user.id,
        week_start=week_start,
        prompt_version="v1",
        status="active",
        summary="Test plan",
    )
    session.add(plan)  # type: ignore[union-attr]
    await session.flush()  # type: ignore[union-attr]

    ps = PlannedSession(
        plan_id=plan.id,
        day_of_week=0,
        sport="gym",
        title="Upper Body",
        duration_minutes=60,
        details=json.dumps({"exercises": [{"name": "Bench Press", "sets": 4}]}),
        notes="Go heavy.",
    )
    session.add(ps)  # type: ignore[union-attr]
    await session.commit()  # type: ignore[union-attr]
    return user.id, plan.id


class TestGetPlan:
    async def test_get_plan_by_id(self, client: AsyncClient) -> None:
        async with test_session() as session:
            _, plan_id = await _seed_user_availability_plan(session)

        resp = await client.get(f"/api/plans/{plan_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["summary"] == "Test plan"
        assert data["status"] == "active"
        assert len(data["sessions"]) == 1
        assert data["sessions"][0]["sport"] == "gym"

    async def test_get_plan_not_found(self, client: AsyncClient) -> None:
        resp = await client.get("/api/plans/999")
        assert resp.status_code == 404

    async def test_get_plan_sessions(self, client: AsyncClient) -> None:
        async with test_session() as session:
            _, plan_id = await _seed_user_availability_plan(session)

        resp = await client.get(f"/api/plans/{plan_id}/sessions")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["title"] == "Upper Body"
        assert data[0]["plan_id"] == plan_id

    async def test_get_sessions_plan_not_found(self, client: AsyncClient) -> None:
        resp = await client.get("/api/plans/999/sessions")
        assert resp.status_code == 404


class TestGetCurrentPlan:
    async def test_no_current_plan(self, client: AsyncClient) -> None:
        resp = await client.get("/api/plans/current")
        assert resp.status_code == 404


async def _seed_plan_with_multiple_sessions(
    session: object, completed_indices: list[int] | None = None
) -> tuple[int, int, list[int]]:
    """Create plan with 3 sessions, optionally marking some completed.

    Returns (user_id, plan_id, session_ids).
    """
    if completed_indices is None:
        completed_indices = []

    user = User(email="test@example.com", name="Test User", fitness_level="intermediate")
    session.add(user)  # type: ignore[union-attr]
    await session.commit()  # type: ignore[union-attr]
    await session.refresh(user)  # type: ignore[union-attr]

    week_start = date(2024, 6, 10)
    plan = WeeklyPlan(
        user_id=user.id,
        week_start=week_start,
        prompt_version="v1",
        status="active",
        summary="Test plan",
    )
    session.add(plan)  # type: ignore[union-attr]
    await session.flush()  # type: ignore[union-attr]

    sessions_data = [
        ("gym", "Upper Body", 0),
        ("swimming", "Endurance Swim", 2),
        ("gym", "Lower Body", 4),
    ]
    session_ids = []
    for i, (sport, title, dow) in enumerate(sessions_data):
        ps = PlannedSession(
            plan_id=plan.id,
            day_of_week=dow,
            sport=sport,
            title=title,
            duration_minutes=60,
            completed=i in completed_indices,
        )
        session.add(ps)  # type: ignore[union-attr]
        await session.flush()  # type: ignore[union-attr]
        session_ids.append(ps.id)

    await session.commit()  # type: ignore[union-attr]
    return user.id, plan.id, session_ids


class TestPlanAdherence:
    async def test_adherence_none_completed(self, client: AsyncClient) -> None:
        async with test_session() as session:
            _, plan_id, _ = await _seed_plan_with_multiple_sessions(session)

        resp = await client.get(f"/api/plans/{plan_id}/adherence")
        assert resp.status_code == 200
        data = resp.json()
        assert data["plan_id"] == plan_id
        assert data["total_sessions"] == 3
        assert data["completed_sessions"] == 0
        assert data["adherence_pct"] == 0.0
        assert len(data["sessions"]) == 3
        assert all(not s["completed"] for s in data["sessions"])

    async def test_adherence_partial(self, client: AsyncClient) -> None:
        async with test_session() as session:
            _, plan_id, _ = await _seed_plan_with_multiple_sessions(
                session, completed_indices=[0, 2]
            )

        resp = await client.get(f"/api/plans/{plan_id}/adherence")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_sessions"] == 3
        assert data["completed_sessions"] == 2
        assert data["adherence_pct"] == 66.7

    async def test_adherence_all_completed(self, client: AsyncClient) -> None:
        async with test_session() as session:
            _, plan_id, _ = await _seed_plan_with_multiple_sessions(
                session, completed_indices=[0, 1, 2]
            )

        resp = await client.get(f"/api/plans/{plan_id}/adherence")
        assert resp.status_code == 200
        data = resp.json()
        assert data["completed_sessions"] == 3
        assert data["adherence_pct"] == 100.0

    async def test_adherence_plan_not_found(self, client: AsyncClient) -> None:
        resp = await client.get("/api/plans/999/adherence")
        assert resp.status_code == 404

    async def test_adherence_sessions_ordered_by_day(self, client: AsyncClient) -> None:
        async with test_session() as session:
            _, plan_id, _ = await _seed_plan_with_multiple_sessions(session)

        resp = await client.get(f"/api/plans/{plan_id}/adherence")
        data = resp.json()
        days = [s["day_of_week"] for s in data["sessions"]]
        assert days == sorted(days)


class TestGeneratePlan:
    async def test_generate_no_availability_409(self, client: AsyncClient) -> None:
        """Generate without availability slots returns 409."""
        async with test_session() as session:
            user = User(email="t@t.com", name="T", fitness_level="beginner")
            session.add(user)
            await session.commit()

        resp = await client.post("/api/plans/generate?week_start=2024-06-10")
        assert resp.status_code == 409
        assert "No availability" in resp.json()["detail"] or "Monday" in resp.json()["detail"]

    async def test_generate_non_monday_409(self, client: AsyncClient) -> None:
        resp = await client.post("/api/plans/generate?week_start=2024-06-12")
        assert resp.status_code == 409


async def _seed_activity(session: object, user_id: int, with_performed_sets: bool = True) -> int:
    """Create an Activity, optionally with a performed set. Returns the activity's external id."""
    activity = Activity(
        user_id=user_id,
        sport="gym",
        title="Push",
        start_time=datetime(2024, 6, 10, 9, 0),
        data_source="logger",
    )
    session.add(activity)  # type: ignore[union-attr]
    await session.flush()  # type: ignore[union-attr]
    if with_performed_sets:
        session.add(  # type: ignore[union-attr]
            GymWorkoutDetail(
                activity_id=activity.id, exercise_title="Bench Press", set_index=1, reps=8
            )
        )
        await session.flush()  # type: ignore[union-attr]
    await session.commit()  # type: ignore[union-attr]
    return activity.external_id


class TestMarkSessionCompleted:
    async def test_mark_completed(self, client: AsyncClient) -> None:
        async with test_session() as session:
            _, plan_id, session_ids = await _seed_plan_with_multiple_sessions(session)

        resp = await client.patch(f"/api/plans/{plan_id}/sessions/{session_ids[0]}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["completed"] is True
        assert data["activity_external_id"] is None

    async def test_mark_completed_with_activity_id(self, client: AsyncClient) -> None:
        async with test_session() as session:
            user_id, plan_id, session_ids = await _seed_plan_with_multiple_sessions(session)
            activity_id = await _seed_activity(session, user_id)

        resp = await client.patch(
            f"/api/plans/{plan_id}/sessions/{session_ids[1]}?activity_external_id={activity_id}"
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["completed"] is True
        assert data["activity_external_id"] == activity_id

    async def test_mark_completed_refuses_empty_activity(self, client: AsyncClient) -> None:
        """An activity with no performed sets is a claim guard refusal, not a success."""
        async with test_session() as session:
            user_id, plan_id, session_ids = await _seed_plan_with_multiple_sessions(session)
            activity_id = await _seed_activity(session, user_id, with_performed_sets=False)

        resp = await client.patch(
            f"/api/plans/{plan_id}/sessions/{session_ids[1]}?activity_external_id={activity_id}"
        )
        assert resp.status_code == 409
        assert "performed sets" in resp.json()["detail"]

        adherence = await client.get(f"/api/plans/{plan_id}/adherence")
        session_data = next(
            s for s in adherence.json()["sessions"] if s["session_id"] == session_ids[1]
        )
        assert session_data["completed"] is False
        assert session_data["activity_external_id"] is None

    async def test_mark_completed_refuses_already_answered_session(
        self, client: AsyncClient
    ) -> None:
        """A session already claimed by one activity can't be reclaimed by a different one."""
        async with test_session() as session:
            user_id, plan_id, session_ids = await _seed_plan_with_multiple_sessions(session)
            first_activity_id = await _seed_activity(session, user_id)
            second_activity_id = await _seed_activity(session, user_id)

        first = await client.patch(
            f"/api/plans/{plan_id}/sessions/{session_ids[0]}?activity_external_id={first_activity_id}"
        )
        assert first.status_code == 200

        second = await client.patch(
            f"/api/plans/{plan_id}/sessions/{session_ids[0]}?activity_external_id={second_activity_id}"
        )
        assert second.status_code == 409
        assert "already answered" in second.json()["detail"]

    async def test_mark_completed_refuses_activity_linked_to_another_session(
        self, client: AsyncClient
    ) -> None:
        """An activity already claiming one planned session can't also claim a second one."""
        async with test_session() as session:
            user_id, plan_id, session_ids = await _seed_plan_with_multiple_sessions(session)
            activity_id = await _seed_activity(session, user_id)

        first = await client.patch(
            f"/api/plans/{plan_id}/sessions/{session_ids[0]}?activity_external_id={activity_id}"
        )
        assert first.status_code == 200

        second = await client.patch(
            f"/api/plans/{plan_id}/sessions/{session_ids[1]}?activity_external_id={activity_id}"
        )
        assert second.status_code == 409
        assert "already claims" in second.json()["detail"]

        adherence = await client.get(f"/api/plans/{plan_id}/adherence")
        session_data = next(
            s for s in adherence.json()["sessions"] if s["session_id"] == session_ids[1]
        )
        assert session_data["completed"] is False
        assert session_data["activity_external_id"] is None

    async def test_mark_session_not_found(self, client: AsyncClient) -> None:
        async with test_session() as session:
            _, plan_id, _ = await _seed_plan_with_multiple_sessions(session)

        resp = await client.patch(f"/api/plans/{plan_id}/sessions/999")
        assert resp.status_code == 404

    async def test_mark_session_plan_not_found(self, client: AsyncClient) -> None:
        resp = await client.patch("/api/plans/999/sessions/1")
        assert resp.status_code == 404


class TestGetCurrentPlanWithData:
    async def test_returns_current_week_plan(self, client: AsyncClient) -> None:
        """When a plan exists for current week's Monday, return it."""
        from datetime import timedelta

        today = current_clock().today()
        current_monday = today - timedelta(days=today.weekday())

        async with test_session() as session:
            user = User(email="t@t.com", name="T", fitness_level="intermediate")
            session.add(user)
            await session.commit()
            await session.refresh(user)

            plan = WeeklyPlan(
                user_id=user.id,
                week_start=current_monday,
                prompt_version="v1",
                status="active",
                summary="This week",
            )
            session.add(plan)
            await session.flush()

            ps = PlannedSession(
                plan_id=plan.id,
                day_of_week=0,
                sport="gym",
                title="Monday Gym",
                duration_minutes=60,
            )
            session.add(ps)
            await session.commit()

        resp = await client.get("/api/plans/current")
        assert resp.status_code == 200
        data = resp.json()
        assert data["summary"] == "This week"
        assert len(data["sessions"]) == 1
