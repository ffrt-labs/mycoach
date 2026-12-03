"""The ``hrv_status`` -> ``hrv_last_night_ms`` rename (h205a1b2c3d4) on SQLite (ticket #205).

Upgrades to the layout before it, seeds snapshots with and without last night's HRV,
upgrades, and checks every value moved to the new name; then downgrades and checks they
moved back. The Postgres half (with the Grafana view) is test_hrv_last_night_rename_postgres.py.
"""

import sqlite3
from pathlib import Path

import pytest
from alembic.config import Config

from alembic import command

REPO_ROOT = Path(__file__).resolve().parents[2]
BEFORE = "h199a1b2c3d4"
H205 = "h205a1b2c3d4"
SEEDED = [("2024-06-10", 42.5), ("2024-06-11", None), ("2024-06-12", 61.0)]


def _cfg(ini: str, directory: str, db_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("MYCOACH_DB_URL", f"sqlite+aiosqlite:///{db_path}")
    cfg = Config(str(REPO_ROOT / ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / directory))
    return cfg


def _health(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    return _cfg("alembic_health.ini", "alembic_health", db_path, monkeypatch)


def _rows(db_path: Path, sql: str) -> list[tuple]:  # type: ignore[type-arg]
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def _columns(db_path: Path) -> set[str]:
    return {r[1] for r in _rows(db_path, "PRAGMA table_info(daily_health_snapshots)")}


@pytest.fixture
def before(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_path = tmp_path / "hrv.db"
    command.upgrade(_cfg("alembic.ini", "alembic", db_path, monkeypatch), "head")
    command.upgrade(_health(db_path, monkeypatch), BEFORE)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("INSERT INTO athletes (id, created_at) VALUES (7, '2024-01-01 00:00:00')")
        for day, hrv in SEEDED:
            conn.execute(
                "INSERT INTO daily_health_snapshots "
                "(athlete_id, snapshot_date, data_source, hrv_status, created_at) "
                "VALUES (7, ?, 'garmin', ?, '2024-06-10 09:00:00')",
                (day, hrv),
            )
        conn.commit()
    finally:
        conn.close()
    return db_path


def test_upgrade_keeps_every_value_under_the_new_name(
    before: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(_health(before, monkeypatch), H205)

    columns = _columns(before)
    assert "hrv_last_night_ms" in columns
    assert "hrv_status" not in columns
    assert (
        _rows(
            before,
            "SELECT snapshot_date, hrv_last_night_ms FROM daily_health_snapshots "
            "ORDER BY snapshot_date",
        )
        == SEEDED
    )


def test_downgrade_restores_hrv_status(before: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    command.upgrade(_health(before, monkeypatch), H205)
    command.downgrade(_health(before, monkeypatch), BEFORE)

    columns = _columns(before)
    assert "hrv_last_night_ms" not in columns
    assert (
        _rows(
            before,
            "SELECT snapshot_date, hrv_status FROM daily_health_snapshots ORDER BY snapshot_date",
        )
        == SEEDED
    )
