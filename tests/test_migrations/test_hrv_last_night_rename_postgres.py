"""The ``hrv_status`` -> ``hrv_last_night_ms`` rename (h205a1b2c3d4) on a real Postgres (#205).

Skipped unless ``MYCOACH_TEST_PG_URL`` is set (see test_schema_seam_postgres.py, whose
pre-seam fixture and helpers this reuses). Starts from the layout before the revision,
seeds snapshots, upgrades, and reads the Grafana view as ``grafana_role``.
"""

import pytest
from alembic.config import Config

from alembic import command
from tests.test_migrations.test_schema_seam_postgres import (  # noqa: F401  (fixtures)
    PG_URL,
    _as_role,
    _cfg,
    _rows,
    _run,
    _sql,
    db_bootstrap,
    pg_db,
)

pytestmark = pytest.mark.skipif(not PG_URL, reason="MYCOACH_TEST_PG_URL not set")

BEFORE = "h199a1b2c3d4"
H205 = "h205a1b2c3d4"
# h184a1b2c3d4's daily_metrics column list; the rename may only append to it.
VIEW_COLUMNS = [
    "id", "athlete_id", "user_id", "snapshot_date",
    "resting_hr", "max_hr", "avg_hr",
    "hrv_status", "hrv_7day_avg", "hrv_status_text",
    "sleep_duration_minutes", "sleep_score", "sleep_deep_minutes",
    "sleep_light_minutes", "sleep_rem_minutes", "sleep_awake_minutes",
    "body_battery_high", "body_battery_low", "body_battery_morning", "avg_stress",
    "training_readiness", "training_load", "training_status", "vo2_max",
    "recovery_time_hours", "load_focus",
    "steps", "respiration_avg", "spo2_avg", "intensity_minutes",
    "data_source", "created_at", "updated_at",
]  # fmt: skip


def _health(url: str, monkeypatch: pytest.MonkeyPatch) -> Config:
    return _cfg("alembic_health.ini", "alembic_health", url, monkeypatch)


def _view_columns(url: str) -> list[str]:
    return [
        r[0]
        for r in _rows(
            url,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'health_analytics' AND table_name = 'daily_metrics' "
            "ORDER BY ordinal_position",
        )
    ]


def _view_owner(url: str) -> str:
    return str(
        _rows(
            url,
            "SELECT viewowner FROM pg_views "
            "WHERE schemaname = 'health_analytics' AND viewname = 'daily_metrics'",
        )[0][0]
    )


@pytest.fixture
def before(pg_db: str, monkeypatch: pytest.MonkeyPatch) -> str:  # noqa: F811
    _run(db_bootstrap.run(pg_db, finalize=False))
    command.upgrade(_cfg("alembic.ini", "alembic", pg_db, monkeypatch), "head")
    command.upgrade(_health(pg_db, monkeypatch), BEFORE)
    # The legacy fixture already holds a 2024-06-10 snapshot; give it last night's HRV.
    _sql(
        pg_db,
        "UPDATE health.daily_health_snapshots SET hrv_status = 42.5",
        "INSERT INTO health.daily_health_snapshots (athlete_id, snapshot_date, data_source, "
        "hrv_status, created_at) VALUES (7, '2024-06-11', 'garmin', NULL, now()), "
        "(7, '2024-06-12', 'garmin', 61.0, now())",
    )
    return pg_db


def test_upgrade_keeps_values_and_the_view_serves_both_names_to_grafana(
    before: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = _view_owner(before)
    command.upgrade(_health(before, monkeypatch), H205)

    assert _rows(
        before,
        "SELECT snapshot_date::text, hrv_last_night_ms FROM health.daily_health_snapshots "
        "ORDER BY snapshot_date",
    ) == [("2024-06-10", 42.5), ("2024-06-11", None), ("2024-06-12", 61.0)]
    assert _view_columns(before) == [*VIEW_COLUMNS, "hrv_last_night_ms"]
    assert _view_owner(before) == owner
    assert _as_role(
        before,
        "grafana_role",
        "SELECT hrv_status, hrv_last_night_ms FROM health_analytics.daily_metrics "
        "ORDER BY snapshot_date",
    ) == [(42.5, 42.5), (None, None), (61.0, 61.0)]


def test_downgrade_restores_the_column_and_the_view(
    before: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = _view_owner(before)
    command.upgrade(_health(before, monkeypatch), H205)
    command.downgrade(_health(before, monkeypatch), BEFORE)

    assert _rows(
        before,
        "SELECT hrv_status FROM health.daily_health_snapshots ORDER BY snapshot_date",
    ) == [(42.5,), (None,), (61.0,)]
    assert _view_columns(before) == VIEW_COLUMNS
    assert _view_owner(before) == owner
    assert _as_role(
        before,
        "grafana_role",
        "SELECT hrv_status FROM health_analytics.daily_metrics ORDER BY snapshot_date",
    ) == [(42.5,), (None,), (61.0,)]
