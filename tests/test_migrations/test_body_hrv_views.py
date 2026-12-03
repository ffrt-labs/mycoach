"""The Grafana views for Body measurements and the HRV band (h206a1b2c3d4, ticket #206).

The revision is Postgres-only. These tests run everywhere: they capture the SQL it emits
against a fake Postgres bind, and run it on SQLite where it must be a no-op. The Postgres
half (grants, ownership, rows as ``grafana_role``) is test_body_hrv_views_postgres.py.
"""

import importlib.util
import sqlite3
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from alembic.config import Config

from alembic import command

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = (
    REPO_ROOT / "alembic_health" / "versions" / "h206a1b2c3d4_grafana_body_and_hrv_band_views.py"
)
BEFORE = "h205a1b2c3d4"
H206 = "h206a1b2c3d4"
NOT_PUBLISHED = (
    "note",
    "raw_data",
    "garmin_push_status",
    "garmin_push_attempts",
    "garmin_push_error",
    "garmin_pushed_at",
    "garmin_weigh_in_id",
)


class _FakeDialect:
    name = "postgresql"


class _FakeBind:
    dialect = _FakeDialect()


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("h206_migration", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _emitted(step: str) -> list[str]:
    module = _module()
    executed: list[str] = []
    with (
        patch.object(module.op, "get_bind", return_value=_FakeBind()),
        patch.object(module.op, "execute", side_effect=lambda sql: executed.append(str(sql))),
    ):
        getattr(module, step)()
    return executed


def _statement(statements: list[str], prefix: str) -> str:
    [match] = [s for s in statements if " ".join(s.split()).startswith(prefix)]
    return " ".join(match.split())


def test_the_daily_metrics_view_appends_the_hrv_band_after_its_existing_columns() -> None:
    sql = _statement(
        _emitted("upgrade"), "CREATE OR REPLACE VIEW health_analytics.daily_metrics AS"
    )
    assert (
        "data_source, created_at, updated_at, hrv_last_night_ms, "
        "hrv_baseline_low, hrv_baseline_high, hrv_baseline_low_upper "
        "FROM health.daily_health_snapshots"
    ) in sql
    assert "hrv_last_night_ms AS hrv_status" in sql


def test_the_body_measurements_view_publishes_readings_with_waist_to_height() -> None:
    sql = _statement(_emitted("upgrade"), "CREATE VIEW health_analytics.body_measurements AS")
    for column in (
        "b.id",
        "b.athlete_id",
        "b.athlete_id AS user_id",
        "b.measured_at",
        "b.weight_kg",
        "b.waist_cm",
        "a.height_cm",
        "b.source",
        "b.created_at",
    ):
        assert column in sql
    assert "b.waist_cm / NULLIF(a.height_cm, 0) AS waist_to_height" in sql
    assert "FROM health.body_measurements b LEFT JOIN health.athletes a" in sql


def test_no_free_text_internal_id_or_push_state_column_is_published() -> None:
    joined = "\n".join(_emitted("upgrade") + _emitted("downgrade"))
    for excluded in NOT_PUBLISHED:
        assert excluded not in joined


def test_the_new_view_is_owned_by_health_owner_and_granted_to_grafana() -> None:
    joined = "\n".join(_emitted("upgrade"))
    assert "ALTER VIEW health_analytics.body_measurements OWNER TO health_owner" in joined
    assert "GRANT SELECT ON health_analytics.body_measurements TO grafana_role" in joined


def test_downgrade_drops_the_new_view_and_restores_daily_metrics() -> None:
    statements = _emitted("downgrade")
    joined = "\n".join(statements)
    assert "DROP VIEW health_analytics.body_measurements" in joined
    sql = _statement(statements, "CREATE VIEW health_analytics.daily_metrics AS")
    assert "updated_at, hrv_last_night_ms FROM" in sql
    assert "hrv_baseline" not in sql
    assert "ALTER VIEW health_analytics.daily_metrics OWNER TO health_owner" in joined
    assert "GRANT SELECT ON health_analytics.daily_metrics TO grafana_role" in joined


def _cfg(ini: str, directory: str, db_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("MYCOACH_DB_URL", f"sqlite+aiosqlite:///{db_path}")
    cfg = Config(str(REPO_ROOT / ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / directory))
    return cfg


def test_upgrade_and_downgrade_are_a_no_op_on_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "views.db"
    health = _cfg("alembic_health.ini", "alembic_health", db_path, monkeypatch)
    command.upgrade(_cfg("alembic.ini", "alembic", db_path, monkeypatch), "head")
    command.upgrade(health, BEFORE)

    def schema() -> list[tuple[str, str]]:
        conn = sqlite3.connect(db_path)
        try:
            return conn.execute(
                "SELECT name, sql FROM sqlite_master WHERE name != 'alembic_version_health' "
                "ORDER BY name"
            ).fetchall()
        finally:
            conn.close()

    before = schema()
    command.upgrade(health, H206)
    assert schema() == before
    command.downgrade(health, BEFORE)
    assert schema() == before
