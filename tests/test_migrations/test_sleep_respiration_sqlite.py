"""The sleeping breathing rate migration (h318a1b2c3d4) on SQLite (#318)."""

import json
import sqlite3
from pathlib import Path

import pytest

from alembic import command
from tests.test_migrations.test_hrv_baseline_sqlite import _cfg, _columns, _health, _rows

BEFORE = "h207a1b2c3d4"
H318 = "h318a1b2c3d4"

SEEDED: list[tuple[str, str | None, float | None]] = [
    (
        "2026-06-10",
        json.dumps(
            {"respiration": {"avgSleepRespirationValue": 13, "avgWakingRespirationValue": 15}}
        ),
        13.0,
    ),
    ("2026-06-11", json.dumps({"respiration": {"avgWakingRespirationValue": 15}}), None),
    ("2026-06-12", json.dumps({"respiration": {"avgSleepRespirationValue": -1}}), None),
    ("2026-06-13", json.dumps({"respiration": []}), None),
    ("2026-06-14", json.dumps({"respiration": None}), None),
    ("2026-06-15", "not json", None),
    ("2026-06-16", None, None),
]


@pytest.fixture
def before(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_path = tmp_path / "respiration.db"
    command.upgrade(_cfg("alembic.ini", "alembic", db_path, monkeypatch), "head")
    command.upgrade(_health(db_path, monkeypatch), BEFORE)
    conn = sqlite3.connect(db_path)
    try:
        conn.executemany(
            "INSERT INTO daily_health_snapshots "
            "(athlete_id, snapshot_date, data_source, raw_data, respiration_avg, created_at) "
            "VALUES (7, ?, 'garmin', ?, 15, '2026-06-10 09:00:00')",
            [(day, raw) for day, raw, _ in SEEDED],
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


def test_the_rate_is_backfilled_and_the_waking_average_is_untouched(
    before: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(_health(before, monkeypatch), H318)
    assert _rows(
        before,
        "SELECT snapshot_date, sleep_respiration_avg, respiration_avg "
        "FROM daily_health_snapshots ORDER BY snapshot_date",
    ) == [(day, rate, 15.0) for day, _, rate in SEEDED]


def test_downgrade_drops_the_column(before: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    command.upgrade(_health(before, monkeypatch), H318)
    command.downgrade(_health(before, monkeypatch), BEFORE)
    assert "sleep_respiration_avg" not in _columns(before)
    assert len(_rows(before, "SELECT id FROM daily_health_snapshots")) == len(SEEDED)
