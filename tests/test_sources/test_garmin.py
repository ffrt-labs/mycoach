"""Tests for Garmin source: mappers, source orchestration, and sync endpoint."""

import logging
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from mycoach.models.activity import Activity
from mycoach.models.athlete import Athlete
from mycoach.models.health import DailyHealthSnapshot
from mycoach.models.user import User
from mycoach.sources.garmin.mappers import (
    import_activities,
    import_health_snapshot,
    map_activity,
    map_health_snapshot,
    snapshot_has_data,
)
from mycoach.sources.garmin.source import GarminSource

# ── Sample Garmin API responses ──────────────────────────────────────

SAMPLE_STATS = {
    "restingHeartRate": 58,
    "maxHeartRate": 172,
    "averageHeartRate": 68,
    "totalSteps": 10234,
    "intensityMinutes": 45,
    "bodyBatteryAtWakeTime": 72,
}

SAMPLE_SLEEP = {
    "dailySleepDTO": {
        "sleepTimeSeconds": 28800,  # 480 minutes
        "sleepScores": {"overall": {"value": 82}},
        "deepSleepSeconds": 5400,  # 90 min
        "lightSleepSeconds": 14400,  # 240 min
        "remSleepSeconds": 7200,  # 120 min
        "awakeSleepSeconds": 1800,  # 30 min
    }
}

SAMPLE_HRV = {
    "hrvSummary": {
        "lastNightAvg": 42.5,
        "weeklyAvg": 40.0,
        "status": "BALANCED",
    }
}

SAMPLE_STRESS = {"avgStressLevel": 32}

SAMPLE_BODY_BATTERY = [
    {"charged": 85, "drained": 20},
    {"charged": 60, "drained": 45},
]

SAMPLE_TRAINING_READINESS = {"score": 72}

SAMPLE_TRAINING_STATUS = {
    "trainingLoad": 345.5,
    "trainingStatus": "PRODUCTIVE",
    "mostRecentTrainingLoadBalance": {
        "metricsTrainingLoadBalanceDTOMap": {
            "device1": {
                "primaryTrainingDevice": True,
                "monthlyLoadAerobicLow": 30,
                "monthlyLoadAerobicHigh": 50,
                "monthlyLoadAnaerobic": 20,
                "trainingBalanceFeedbackPhrase": "BALANCED",
            }
        }
    },
}

# Real shape confirmed from a live Garmin payload: a list of daily records,
# not a bare dict.
SAMPLE_MAX_METRICS = [{"generic": {"vo2MaxValue": 48.5}}]

SAMPLE_RESPIRATION = {"avgWakingRespirationValue": 15.2, "avgSleepRespirationValue": 13.0}

SAMPLE_SPO2 = {"averageSpO2": 97.5}

SAMPLE_ACTIVITY_RAW = {
    "activityId": 12345678,
    "activityName": "Morning Swim",
    "activityType": {"typeKey": "lap_swimming"},
    "startTimeLocal": "2024-06-10T07:00:00",
    "duration": 3600.0,
    "averageHR": 142,
    "maxHR": 168,
    "calories": 450,
    "aerobicTrainingEffect": 3.2,
    "anaerobicTrainingEffect": 1.5,
    "activityTrainingLoad": 85.5,
    "recoveryTime": 18,
    "averageSwimCadenceInStrokesPerMinute": 32,
    "averageSwolf": 42.0,
}

SAMPLE_ACTIVITY_GYM = {
    "activityId": 87654321,
    "activityName": "Strength Training",
    "activityType": {"typeKey": "strength_training"},
    "startTimeLocal": "2024-06-10T17:00:00",
    "duration": 4500.0,
    "averageHR": 120,
    "maxHR": 155,
    "calories": 320,
    "aerobicTrainingEffect": 2.0,
    "anaerobicTrainingEffect": 2.8,
}


# ── Health Snapshot Mapper Tests ─────────────────────────────────────


class TestMapHealthSnapshot:
    def test_full_snapshot(self) -> None:
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2024, 6, 10),
            stats=SAMPLE_STATS,
            sleep=SAMPLE_SLEEP,
            hrv=SAMPLE_HRV,
            stress=SAMPLE_STRESS,
            body_battery=SAMPLE_BODY_BATTERY,
            training_readiness=SAMPLE_TRAINING_READINESS,
            training_status=SAMPLE_TRAINING_STATUS,
            max_metrics=SAMPLE_MAX_METRICS,
            respiration=SAMPLE_RESPIRATION,
            spo2=SAMPLE_SPO2,
        )
        assert snapshot.user_id == 1
        assert snapshot.snapshot_date == date(2024, 6, 10)
        assert snapshot.resting_hr == 58
        assert snapshot.max_hr == 172
        assert snapshot.avg_hr == 68
        assert snapshot.hrv_last_night_ms == 42.5
        assert snapshot.hrv_7day_avg == 40.0
        assert snapshot.sleep_duration_minutes == 480
        assert snapshot.sleep_score == 82
        assert snapshot.sleep_deep_minutes == 90
        assert snapshot.sleep_light_minutes == 240
        assert snapshot.sleep_rem_minutes == 120
        assert snapshot.sleep_awake_minutes == 30
        assert snapshot.body_battery_high == 85
        assert snapshot.body_battery_low == 20
        assert snapshot.avg_stress == 32
        assert snapshot.training_readiness == 72
        assert snapshot.training_load == 345.5
        assert snapshot.training_status == "PRODUCTIVE"
        assert snapshot.vo2_max == 48.5
        assert snapshot.steps == 10234
        assert snapshot.respiration_avg == 15.2
        assert snapshot.sleep_respiration_avg == 13.0
        assert snapshot.spo2_avg == 97.5
        assert snapshot.intensity_minutes == 45
        assert snapshot.hrv_status_text == "BALANCED"
        assert snapshot.body_battery_morning == 72
        assert snapshot.load_focus is not None
        import json

        lf = json.loads(snapshot.load_focus)
        assert lf["aerobic_low"] == 30
        assert lf["aerobic_high"] == 50
        assert lf["anaerobic"] == 20
        assert snapshot.data_source == "garmin"
        assert snapshot.raw_data is not None

    def test_stats_only(self) -> None:
        """Handles missing optional data gracefully."""
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2024, 6, 10),
            stats=SAMPLE_STATS,
        )
        assert snapshot.resting_hr == 58
        assert snapshot.steps == 10234
        assert snapshot.sleep_duration_minutes is None
        assert snapshot.hrv_last_night_ms is None
        assert snapshot.body_battery_high is None
        assert snapshot.vo2_max is None
        assert snapshot.hrv_status_text is None
        assert snapshot.body_battery_morning == 72
        assert snapshot.load_focus is None

    def test_empty_stats(self) -> None:
        """Empty stats still creates a valid snapshot."""
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2024, 6, 10),
            stats={},
        )
        assert snapshot.resting_hr is None
        assert snapshot.steps is None

    def test_list_shaped_responses_ignored(self) -> None:
        """Garmin sometimes returns a list instead of a dict for 'today' fields
        (e.g. training readiness before it's finalized); mapping must not crash."""
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2024, 6, 10),
            stats=SAMPLE_STATS,
            hrv=[],
            sleep=[],
            stress=[{"unexpected": "shape"}],
            training_readiness=[],
            training_status=[],
            respiration=[],
            spo2=[],
        )
        assert snapshot.hrv_last_night_ms is None
        assert snapshot.sleep_duration_minutes is None
        assert snapshot.avg_stress is None
        assert snapshot.training_readiness is None
        assert snapshot.training_load is None
        assert snapshot.respiration_avg is None
        assert snapshot.sleep_respiration_avg is None
        assert snapshot.spo2_avg is None

    def test_max_metrics_empty_list_no_data_that_day(self) -> None:
        """Garmin returns [] (not a crash-worthy shape) when there's no vo2
        data for the queried day — must yield None, not raise."""
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2024, 6, 10),
            stats=SAMPLE_STATS,
            max_metrics=[],
        )
        assert snapshot.vo2_max is None

    def test_max_metrics_dict_shape_still_supported(self) -> None:
        """Defensive fallback: a bare dict (in case some account/version
        returns one directly) should still be handled without crashing."""
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2024, 6, 10),
            stats=SAMPLE_STATS,
            max_metrics={"generic": {"vo2MaxValue": 51.2}},
        )
        assert snapshot.vo2_max == 51.2

    def test_list_shaped_nested_fields_ignored(self) -> None:
        """A top-level dict whose nested substructure is a list (e.g. Garmin's
        'today' dailySleepDTO/hrvSummary before it's finalized) must not crash."""
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2024, 6, 10),
            stats=SAMPLE_STATS,
            hrv={"hrvSummary": [{"unexpected": "shape"}]},
            sleep={"dailySleepDTO": [{"unexpected": "shape"}]},
            body_battery=[{"charged": 80}, ["not", "a", "dict"], {"drained": 10}],
        )
        assert snapshot.hrv_last_night_ms is None
        assert snapshot.sleep_duration_minutes is None
        assert snapshot.body_battery_high == 80
        assert snapshot.body_battery_low == 10

    def test_sleep_scores_non_dict_ignored(self) -> None:
        """dailySleepDTO.sleepScores can also come back non-dict; must not crash."""
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2024, 6, 10),
            stats=SAMPLE_STATS,
            sleep={"dailySleepDTO": {"sleepTimeSeconds": 28800, "sleepScores": []}},
        )
        assert snapshot.sleep_duration_minutes == 480
        assert snapshot.sleep_score is None


# ── Activity Mapper Tests ────────────────────────────────────────────


class TestMapHrvBaseline:
    """Garmin's personal HRV baseline band (#197).

    Shape per garth's HRVSummary / Garmin's hrv-service response:
    ``hrvSummary.baseline = {lowUpper, balancedLow, balancedUpper, markerValue}``.
    """

    def test_maps_the_baseline_band(self) -> None:
        hrv = {
            "hrvSummary": {
                "calendarDate": "2024-06-10",
                "weeklyAvg": 52,
                "lastNightAvg": 48,
                "lastNight5MinHigh": 70,
                "baseline": {
                    "lowUpper": 43,
                    "balancedLow": 47,
                    "balancedUpper": 58,
                    "markerValue": 0.45,
                },
                "status": "BALANCED",
                "feedbackPhrase": "HRV_BALANCED_2",
            },
            "hrvReadings": [],
        }
        snapshot = map_health_snapshot(
            user_id=1, snapshot_date=date(2024, 6, 10), stats={}, hrv=hrv
        )
        assert snapshot.hrv_baseline_low == 47
        assert snapshot.hrv_baseline_high == 58
        assert snapshot.hrv_baseline_low_upper == 43

    def test_missing_baseline_leaves_the_band_empty(self) -> None:
        for hrv in (SAMPLE_HRV, {"hrvSummary": {"weeklyAvg": 40, "baseline": None}}, None):
            snapshot = map_health_snapshot(
                user_id=1, snapshot_date=date(2024, 6, 10), stats={}, hrv=hrv
            )
            assert snapshot.hrv_baseline_low is None
            assert snapshot.hrv_baseline_high is None
            assert snapshot.hrv_baseline_low_upper is None


class TestMapActivity:
    def test_swimming_activity(self) -> None:
        activity = map_activity(user_id=1, raw=SAMPLE_ACTIVITY_RAW)
        assert activity.sport == "swimming"
        assert activity.title == "Morning Swim"
        assert activity.avg_hr == 142
        assert activity.max_hr == 168
        assert activity.calories == 450
        assert activity.duration_minutes == 60
        assert activity.data_source == "garmin"
        assert activity.training_effect_aerobic == 3.2
        assert activity.end_time is not None
        assert activity.epoc == 85.5
        assert activity.recovery_time_minutes == 18
        assert activity.avg_cadence == 32
        assert activity.avg_swolf == 42.0

    def test_gym_activity(self) -> None:
        activity = map_activity(user_id=1, raw=SAMPLE_ACTIVITY_GYM)
        assert activity.sport == "gym"
        assert activity.title == "Strength Training"
        assert activity.duration_minutes == 75

    def test_unknown_activity_type(self) -> None:
        raw = {**SAMPLE_ACTIVITY_RAW, "activityType": {"typeKey": "pickleball"}}
        activity = map_activity(user_id=1, raw=raw)
        assert activity.sport == "other"

    def test_missing_fields(self) -> None:
        raw = {
            "activityId": 99999,
            "activityType": {"typeKey": "running"},
            "startTimeLocal": "2024-06-10T08:00:00",
        }
        activity = map_activity(user_id=1, raw=raw)
        assert activity.sport == "running"
        assert activity.title == "running"
        assert activity.avg_hr is None
        assert activity.duration_minutes is None
        assert activity.epoc is None
        assert activity.recovery_time_minutes is None
        assert activity.avg_cadence is None
        assert activity.avg_swolf is None

    def test_running_cadence(self) -> None:
        """Running cadence uses averageRunningCadenceInStepsPerMinute."""
        raw = {
            "activityId": 55555,
            "activityType": {"typeKey": "running"},
            "startTimeLocal": "2024-06-10T08:00:00",
            "averageRunningCadenceInStepsPerMinute": 170,
        }
        activity = map_activity(user_id=1, raw=raw)
        assert activity.avg_cadence == 170


# ── DB Import Tests ──────────────────────────────────────────────────


async def _create_user(session):  # type: ignore[no-untyped-def]
    user = User(name="Test User", email="test@example.com", fitness_level="intermediate")
    session.add(user)
    await session.flush()
    # the health side knows the athlete (the same id, by the interim convention)
    session.add(Athlete(id=user.id))
    await session.flush()
    return user


class TestImportHealthSnapshot:
    async def test_import_new_snapshot(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            snapshot = map_health_snapshot(
                user_id=user.id,
                snapshot_date=date(2024, 6, 10),
                stats=SAMPLE_STATS,
            )
            created = await import_health_snapshot(session, snapshot)
            await session.commit()

            assert created is True
            result = await session.execute(select(DailyHealthSnapshot))
            rows = result.scalars().all()
            assert len(rows) == 1
            assert rows[0].resting_hr == 58

    async def test_skip_duplicate_snapshot(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            s1 = map_health_snapshot(
                user_id=user.id, snapshot_date=date(2024, 6, 10), stats=SAMPLE_STATS
            )
            await import_health_snapshot(session, s1)
            await session.commit()

            s2 = map_health_snapshot(
                user_id=user.id, snapshot_date=date(2024, 6, 10), stats=SAMPLE_STATS
            )
            created = await import_health_snapshot(session, s2)
            assert created is False

    async def test_different_sources_coexist_for_same_date(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        """Two different data sources for the same user+date coexist as separate rows."""
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            garmin_snapshot = map_health_snapshot(
                user_id=user.id, snapshot_date=date(2024, 6, 10), stats=SAMPLE_STATS
            )
            garmin_snapshot.data_source = "garmin"
            await import_health_snapshot(session, garmin_snapshot)
            await session.commit()

            hevy_snapshot = map_health_snapshot(
                user_id=user.id, snapshot_date=date(2024, 6, 10), stats=SAMPLE_STATS
            )
            hevy_snapshot.data_source = "hevy"
            created = await import_health_snapshot(session, hevy_snapshot)
            await session.commit()

            assert created is True
            result = await session.execute(select(DailyHealthSnapshot))
            rows = result.scalars().all()
            assert len(rows) == 2
            assert {row.data_source for row in rows} == {"garmin", "hevy"}

    async def test_resync_fills_in_a_baseline_band_that_arrived_later(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            day = date(2024, 6, 10)
            first = map_health_snapshot(user_id=user.id, snapshot_date=day, stats=SAMPLE_STATS)
            await import_health_snapshot(session, first)
            await session.commit()

            with_band = {
                "hrvSummary": {
                    "weeklyAvg": 52,
                    "baseline": {"lowUpper": 43, "balancedLow": 47, "balancedUpper": 58},
                }
            }
            second = map_health_snapshot(
                user_id=user.id, snapshot_date=day, stats=SAMPLE_STATS, hrv=with_band
            )
            await import_health_snapshot(session, second)
            await session.commit()

            row = (await session.execute(select(DailyHealthSnapshot))).scalar_one()
            assert (row.hrv_baseline_low, row.hrv_baseline_high, row.hrv_baseline_low_upper) == (
                47,
                58,
                43,
            )

    async def test_updated_at_bumped_even_when_no_field_changes(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        """updated_at advances on every successful touch, not just on real changes.

        This is what the dashboard's "last synced" stamp relies on — a re-sync
        that UPSERTs identical data must still move the stamp.
        """
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            s1 = map_health_snapshot(
                user_id=user.id, snapshot_date=date(2024, 6, 10), stats=SAMPLE_STATS
            )
            await import_health_snapshot(session, s1)
            await session.commit()

            result = await session.execute(select(DailyHealthSnapshot))
            row = result.scalar_one()
            assert row.updated_at is None

            s2 = map_health_snapshot(
                user_id=user.id, snapshot_date=date(2024, 6, 10), stats=SAMPLE_STATS
            )
            created = await import_health_snapshot(session, s2)
            await session.commit()

            assert created is False
            result = await session.execute(select(DailyHealthSnapshot))
            row = result.scalar_one()
            assert row.updated_at is not None


class TestImportActivities:
    async def test_import_new_activities(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            result = await import_activities(
                session, user.id, [SAMPLE_ACTIVITY_RAW, SAMPLE_ACTIVITY_GYM]
            )
            await session.commit()

            assert result.activities_created == 2
            assert result.activities_skipped == 0

            activities = (await session.execute(select(Activity))).scalars().all()
            assert len(activities) == 2

    async def test_skip_duplicate_activity(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            await import_activities(session, user.id, [SAMPLE_ACTIVITY_RAW])
            await session.commit()

            result = await import_activities(session, user.id, [SAMPLE_ACTIVITY_RAW])
            assert result.activities_created == 0
            assert result.activities_skipped == 1

    async def test_import_keeps_the_raw_payload_as_an_immutable_source_record(
        self,
        setup_db,  # type: ignore[no-untyped-def]
    ) -> None:
        from mycoach.models.source_record import CanonicalActivitySource, SourceRecord
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            await import_activities(session, user.id, [SAMPLE_ACTIVITY_RAW])
            await session.commit()

            record = (await session.execute(select(SourceRecord))).scalar_one()
            assert (record.source, record.external_id) == ("garmin", "12345678")
            assert record.raw_payload["activityName"] == "Morning Swim"
            activity = (await session.execute(select(Activity))).scalar_one()
            assert activity.data_source == "garmin"
            link = (await session.execute(select(CanonicalActivitySource))).scalar_one()
            assert link.canonical_activity_id == activity.id

    async def test_a_resync_does_not_resurrect_an_activity_linked_onto_a_gym_one(
        self,
        setup_db,  # type: ignore[no-untyped-def]
    ) -> None:
        """Linking deletes the Garmin-only canonical activity; its source record remembers."""
        from mycoach.sources.importer import import_workouts
        from mycoach.sources.reconcile import link_garmin_to_gym
        from mycoach.sources.workout_import import WorkoutImport
        from tests.conftest import test_session

        raw = {**SAMPLE_ACTIVITY_GYM}
        async with test_session() as session:
            user = await _create_user(session)
            await import_activities(session, user.id, [raw])
            start = (await session.execute(select(Activity.start_time))).scalar_one()
            await import_workouts(
                session,
                user.id,
                [WorkoutImport(title="Push", start_time=start, external_id="uuid-1")],
                source="logger",
            )
            await session.commit()
            assert (await link_garmin_to_gym(session, user.id)).linked == 1
            await session.commit()

            result = await import_activities(session, user.id, [raw])
            await session.commit()
            assert (result.activities_created, result.activities_skipped) == (0, 1)
            assert len((await session.execute(select(Activity))).scalars().all()) == 1

    async def test_activity_missing_id(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import test_session

        async with test_session() as session:
            user = await _create_user(session)
            bad = {"activityType": {"typeKey": "running"}, "activityName": "No ID"}
            result = await import_activities(session, user.id, [bad])
            assert result.activities_created == 0
            assert result.errors is not None
            assert len(result.errors) == 1


# ── GarminSource Integration Tests ──────────────────────────────────


class TestGarminSource:
    async def test_fetch_and_import(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import test_session

        mock_client = MagicMock()
        mock_client.connect.return_value = True
        mock_client.get_stats.return_value = SAMPLE_STATS
        mock_client.get_sleep_data.return_value = SAMPLE_SLEEP
        mock_client.get_hrv_data.return_value = SAMPLE_HRV
        mock_client.get_stress_data.return_value = SAMPLE_STRESS
        mock_client.get_body_battery.return_value = SAMPLE_BODY_BATTERY
        mock_client.get_training_readiness.return_value = SAMPLE_TRAINING_READINESS
        mock_client.get_training_status.return_value = SAMPLE_TRAINING_STATUS
        mock_client.get_max_metrics.return_value = SAMPLE_MAX_METRICS
        mock_client.get_respiration_data.return_value = SAMPLE_RESPIRATION
        mock_client.get_spo2_data.return_value = SAMPLE_SPO2
        mock_client.get_activities_by_date.return_value = [SAMPLE_ACTIVITY_RAW]

        source = GarminSource(client=mock_client)

        async with test_session() as session:
            user = await _create_user(session)
            await session.commit()

            since = datetime(2024, 6, 10)
            result = await source.fetch_and_import(session, user.id, since=since)

            assert result.source_type == "garmin"
            assert result.activities_created == 1
            assert result.health_snapshots_created >= 1
            # All fields populated for every day -> no "no usable data" flag.
            assert result.errors is None

    async def test_list_shaped_stats_for_today_does_not_crash(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        """Garmin's daily-stats endpoint can return a non-empty list instead of
        a dict for 'today' before it's finalized; the day must be skipped, not crash."""
        from tests.conftest import test_session

        mock_client = MagicMock()
        mock_client.get_stats.return_value = [{"unexpected": "shape"}]
        mock_client.get_sleep_data.return_value = None
        mock_client.get_hrv_data.return_value = None
        mock_client.get_stress_data.return_value = None
        mock_client.get_body_battery.return_value = None
        mock_client.get_training_readiness.return_value = None
        mock_client.get_training_status.return_value = None
        mock_client.get_max_metrics.return_value = None
        mock_client.get_respiration_data.return_value = None
        mock_client.get_spo2_data.return_value = None
        mock_client.get_activities_by_date.return_value = []

        source = GarminSource(client=mock_client)

        async with test_session() as session:
            user = await _create_user(session)
            await session.commit()

            since = datetime(2024, 6, 10)
            result = await source.fetch_and_import(session, user.id, since=since)

            assert result.health_snapshots_created >= 1
            # Every field ended up empty/non-dict -> flagged, but no crash.
            assert result.errors is not None
            assert any("no usable Garmin health data" in e for e in result.errors)

    def test_partial_day_logs_which_content_fields_are_null(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A day with some fields but no sleep must log which content came back null.

        The old per-field ``field_status`` INFO log was deleted along with its
        misleading ``isinstance`` checks, but a *partially*-populated day now
        logs nothing at all: ``has_data`` is True so the empty-day WARNING never
        fires, and nothing raised so nothing lands in ``errors``. That silent
        partial shape is exactly the 13/08 symptom the spec opens with.
        """
        mock_client = MagicMock()
        mock_client.get_stats.return_value = SAMPLE_STATS
        mock_client.get_sleep_data.return_value = None
        mock_client.get_hrv_data.return_value = None
        mock_client.get_stress_data.return_value = None
        mock_client.get_body_battery.return_value = None
        mock_client.get_training_readiness.return_value = None
        mock_client.get_training_status.return_value = None
        mock_client.get_max_metrics.return_value = None
        mock_client.get_respiration_data.return_value = None
        mock_client.get_spo2_data.return_value = None

        source = GarminSource(client=mock_client)

        with caplog.at_level(logging.INFO):
            _, has_data, failures = source._fetch_health_for_day(1, date(2026, 8, 13))

        assert has_data is True
        assert failures == []
        info_logs = [r for r in caplog.records if r.levelno == logging.INFO]
        assert any(
            "sleep_duration_minutes" in r.message and "partial data" in r.message for r in info_logs
        )

    async def test_auth_failure(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        mock_client = MagicMock()
        mock_client.connect.return_value = False

        source = GarminSource(client=mock_client)
        assert await source.authenticate() is False

    async def test_missing_user_returns_clean_error(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        """No profile created yet -> a clean error, not an FK crash."""
        from tests.conftest import test_session

        mock_client = MagicMock()
        source = GarminSource(client=mock_client)

        async with test_session() as session:
            result = await source.fetch_and_import(
                session, user_id=999, since=datetime(2024, 6, 10)
            )

        assert result.health_snapshots_created == 0
        assert result.errors is not None
        assert "No profile found" in result.errors[0]
        mock_client.get_stats.assert_not_called()

    async def test_health_fetch_error_does_not_poison_session(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        """A failure mapping one day's health data must not break later commits."""
        from tests.conftest import test_session

        mock_client = MagicMock()
        mock_client.get_stats.return_value = SAMPLE_STATS
        mock_client.get_sleep_data.return_value = None
        mock_client.get_hrv_data.return_value = None
        mock_client.get_stress_data.return_value = None
        mock_client.get_body_battery.return_value = None
        # Force a mapping failure via a non-dict, non-list value (raises inside mapping).
        mock_client.get_training_readiness.return_value = SAMPLE_TRAINING_READINESS
        mock_client.get_training_status.return_value = SAMPLE_TRAINING_STATUS
        mock_client.get_max_metrics.return_value = None
        mock_client.get_respiration_data.return_value = None
        mock_client.get_spo2_data.return_value = None
        mock_client.get_activities_by_date.return_value = [SAMPLE_ACTIVITY_RAW]

        source = GarminSource(client=mock_client)

        async with test_session() as session:
            user = await _create_user(session)
            await session.commit()

            with patch(
                "mycoach.sources.garmin.source.import_health_snapshot",
                side_effect=[Exception("boom"), True],
            ):
                result = await source.fetch_and_import(
                    session, user.id, since=datetime(2024, 6, 10)
                )

            # The second day (and the activities import) still commit successfully.
            assert result.activities_created == 1
            assert any("Health fetch failed" in e for e in (result.errors or []))

    async def test_null_skeleton_day_is_flagged_as_empty(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        """A dict-shaped but all-null Garmin response must count as no data."""
        from tests.conftest import test_session

        mock_client = MagicMock()
        mock_client.get_stats.return_value = {"calendarDate": "2026-08-14"}
        mock_client.get_sleep_data.return_value = {"dailySleepDTO": {}}
        mock_client.get_hrv_data.return_value = {"hrvSummary": {}}
        mock_client.get_stress_data.return_value = {}
        mock_client.get_body_battery.return_value = []
        mock_client.get_training_readiness.return_value = {}
        mock_client.get_training_status.return_value = {}
        mock_client.get_max_metrics.return_value = []
        mock_client.get_respiration_data.return_value = {}
        mock_client.get_spo2_data.return_value = {}
        mock_client.get_activities_by_date.return_value = []

        source = GarminSource(client=mock_client)

        async with test_session() as session:
            user = await _create_user(session)
            await session.commit()

            result = await source.fetch_and_import(session, user.id, since=datetime(2026, 8, 14))

            assert result.errors is not None
            assert any("no usable Garmin health data" in e for e in result.errors)

    async def test_empty_days_exposed_as_structured_dates(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        """Callers must be able to ask 'was this day empty?' without parsing prose."""
        from tests.conftest import test_session

        mock_client = MagicMock()
        mock_client.get_stats.return_value = {"calendarDate": "2026-08-14"}
        mock_client.get_sleep_data.return_value = {}
        mock_client.get_hrv_data.return_value = {}
        mock_client.get_stress_data.return_value = {}
        mock_client.get_body_battery.return_value = []
        mock_client.get_training_readiness.return_value = {}
        mock_client.get_training_status.return_value = {}
        mock_client.get_max_metrics.return_value = []
        mock_client.get_respiration_data.return_value = {}
        mock_client.get_spo2_data.return_value = {}
        mock_client.get_activities_by_date.return_value = []

        source = GarminSource(client=mock_client)

        async with test_session() as session:
            user = await _create_user(session)
            await session.commit()

            result = await source.fetch_and_import(session, user.id, since=datetime(2026, 8, 14))

            assert date(2026, 8, 14) in result.empty_health_days

    async def test_api_exception_reported_separately_from_emptiness(self, setup_db) -> None:  # type: ignore[no-untyped-def]
        """A crashed endpoint must not masquerade as a day with no data."""
        from tests.conftest import test_session

        mock_client = MagicMock()
        mock_client.get_stats.return_value = SAMPLE_STATS
        mock_client.get_sleep_data.side_effect = RuntimeError("401 Unauthorized")
        mock_client.get_hrv_data.return_value = SAMPLE_HRV
        mock_client.get_stress_data.return_value = SAMPLE_STRESS
        mock_client.get_body_battery.return_value = SAMPLE_BODY_BATTERY
        mock_client.get_training_readiness.return_value = SAMPLE_TRAINING_READINESS
        mock_client.get_training_status.return_value = SAMPLE_TRAINING_STATUS
        mock_client.get_max_metrics.return_value = SAMPLE_MAX_METRICS
        mock_client.get_respiration_data.return_value = SAMPLE_RESPIRATION
        mock_client.get_spo2_data.return_value = SAMPLE_SPO2
        mock_client.get_activities_by_date.return_value = []

        source = GarminSource(client=mock_client)

        async with test_session() as session:
            user = await _create_user(session)
            await session.commit()

            result = await source.fetch_and_import(session, user.id, since=datetime(2026, 8, 14))

            assert result.errors is not None
            assert any("get_sleep_data" in e for e in result.errors)
            # The day still had other content, so it is not an "empty" day.
            assert result.empty_health_days == []


# ── API Endpoint Tests ───────────────────────────────────────────────


class TestSyncGarminEndpoint:
    @patch("mycoach.api.routes.sources.GarminSource")
    async def test_sync_success(self, mock_source_cls, client) -> None:  # type: ignore[no-untyped-def]
        from tests.conftest import test_session

        async with test_session() as session:
            await _create_user(session)
            await session.commit()

        mock_source = MagicMock()
        mock_source_cls.return_value = mock_source
        mock_source.authenticate = AsyncMock(return_value=True)
        mock_source.fetch_and_import = AsyncMock(
            return_value=MagicMock(
                activities_created=2,
                activities_skipped=0,
                health_snapshots_created=3,
                errors=None,
            )
        )

        resp = await client.post("/api/sources/sync/garmin")
        assert resp.status_code == 200
        data = resp.json()
        assert data["activities_created"] == 2
        assert data["health_snapshots_created"] == 3

    @patch("mycoach.api.routes.sources.GarminSource")
    async def test_sync_auth_failure(self, mock_source_cls, client) -> None:  # type: ignore[no-untyped-def]
        mock_source = MagicMock()
        mock_source_cls.return_value = mock_source
        mock_source.authenticate = AsyncMock(return_value=False)

        resp = await client.post("/api/sources/sync/garmin")
        assert resp.status_code == 503

    @patch("mycoach.api.routes.sources.GarminSource")
    async def test_sync_with_days_param(self, mock_source_cls, client) -> None:  # type: ignore[no-untyped-def]
        mock_source = MagicMock()
        mock_source_cls.return_value = mock_source
        mock_source.authenticate = AsyncMock(return_value=True)
        mock_source.fetch_and_import = AsyncMock(
            return_value=MagicMock(
                activities_created=0,
                activities_skipped=0,
                health_snapshots_created=0,
                errors=None,
            )
        )

        resp = await client.post("/api/sources/sync/garmin?days=14")
        assert resp.status_code == 200


class TestSnapshotHasData:
    def test_all_null_skeleton_has_no_data(self) -> None:
        """Garmin's empty-day response is a valid dict of nulls — not data."""
        skeleton = {
            "restingHeartRate": None,
            "maxHeartRate": None,
            "totalSteps": None,
            "calendarDate": "2026-08-14",
        }
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2026, 8, 14),
            stats=skeleton,
            sleep={"dailySleepDTO": {}},
            hrv={"hrvSummary": {}},
        )
        assert snapshot_has_data(snapshot) is False

    def test_populated_snapshot_has_data(self) -> None:
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2026, 8, 13),
            stats=SAMPLE_STATS,
            sleep=SAMPLE_SLEEP,
        )
        assert snapshot_has_data(snapshot) is True

    def test_raw_data_alone_is_not_data(self) -> None:
        """raw_data is always set, so it must not count as content."""
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2026, 8, 14),
            stats={"calendarDate": "2026-08-14"},
        )
        assert snapshot.raw_data is not None
        assert snapshot_has_data(snapshot) is False

    def test_zero_valued_metric_counts_as_data(self) -> None:
        """A zero is a real reading, not Garmin's null skeleton.

        ``_safe_int(0)`` returns ``0``, not ``None``, so a snapshot whose only
        non-null value is a zero-valued metric (e.g. a genuine 0-step rest day)
        is treated as data. This is the intended behaviour: Garmin's actual
        empty-day payload is all-null, never a zero — a zero means Garmin
        answered with a real, if uneventful, value. Treating it as "no data"
        would wrongly skip a briefing for a day Garmin did answer. If Garmin
        ever sends a zero to *mean* "no reading" this pins the fact that
        ``snapshot_has_data`` would score it as data anyway, so a future fix
        for that must touch this test.
        """
        snapshot = map_health_snapshot(
            user_id=1,
            snapshot_date=date(2026, 8, 14),
            stats={"totalSteps": 0},
        )
        assert snapshot.steps == 0
        assert snapshot_has_data(snapshot) is True


class TestLastDeviceUpload:
    """When the watch last reached Garmin — the one fact an alert can act on."""

    def test_reads_the_upload_time_as_epoch_milliseconds(self) -> None:
        client = MagicMock()
        client.get_device_last_used.return_value = {
            "lastUsedDeviceUploadTime": 1755577764000,
            "lastUsedDeviceName": "Forerunner 255 Music",
        }
        upload = GarminSource(client=client).get_last_device_upload()

        assert upload is not None
        assert upload.uploaded_at == datetime(2025, 8, 19, 4, 29, 24, tzinfo=UTC)
        assert upload.device_name == "Forerunner 255 Music"

    def test_returns_none_when_garmin_raises(self) -> None:
        """This only decorates an alert already going out; losing it must not lose that."""
        client = MagicMock()
        client.get_device_last_used.side_effect = RuntimeError("401")
        assert GarminSource(client=client).get_last_device_upload() is None

    def test_returns_none_when_the_field_is_absent(self) -> None:
        client = MagicMock()
        client.get_device_last_used.return_value = {"lastUsedDeviceName": "Forerunner"}
        assert GarminSource(client=client).get_last_device_upload() is None

    def test_tolerates_a_device_with_no_name(self) -> None:
        client = MagicMock()
        client.get_device_last_used.return_value = {"lastUsedDeviceUploadTime": 1755577764000}
        upload = GarminSource(client=client).get_last_device_upload()

        assert upload is not None
        assert upload.device_name is None


def test_load_focus_keeps_garmins_target_ranges() -> None:
    """The recap draws a load bar only against a target range (#242)."""
    import json

    balance = SAMPLE_TRAINING_STATUS["mostRecentTrainingLoadBalance"][
        "metricsTrainingLoadBalanceDTOMap"
    ]["device1"] | {
        "monthlyLoadAerobicLowTargetMin": 200,
        "monthlyLoadAerobicLowTargetMax": 450,
        "monthlyLoadAerobicHighTargetMin": 150,
        "monthlyLoadAerobicHighTargetMax": 380,
        "monthlyLoadAnaerobicTargetMin": 40,
        "monthlyLoadAnaerobicTargetMax": 160,
    }
    status = SAMPLE_TRAINING_STATUS | {
        "mostRecentTrainingLoadBalance": {"metricsTrainingLoadBalanceDTOMap": {"d": balance}}
    }

    snapshot = map_health_snapshot(
        user_id=1, snapshot_date=date(2024, 6, 10), stats=SAMPLE_STATS, training_status=status
    )

    lf = json.loads(snapshot.load_focus or "{}")
    assert (lf["aerobic_low_target_min"], lf["aerobic_low_target_max"]) == (200, 450)
    assert (lf["aerobic_high_target_min"], lf["aerobic_high_target_max"]) == (150, 380)
    assert (lf["anaerobic_target_min"], lf["anaerobic_target_max"]) == (40, 160)


@pytest.mark.parametrize("value", [None, 0, -1, "n/a"])
def test_a_sleeping_breathing_rate_that_is_no_reading_is_null(value: object) -> None:
    snapshot = map_health_snapshot(
        1, date(2026, 12, 1), {}, respiration={"avgSleepRespirationValue": value}
    )
    assert snapshot.sleep_respiration_avg is None
