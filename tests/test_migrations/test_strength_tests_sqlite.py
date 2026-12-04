"""The Strength tests migration (h207a1b2c3d4) on SQLite (ticket #207)."""

import sqlite3
from pathlib import Path

import pytest
from alembic.config import Config

from alembic import command
from mycoach.tools import migrate

REPO_ROOT = Path(__file__).resolve().parents[2]
H206 = "h206a1b2c3d4"  # the revision before h207
H207 = "h207a1b2c3d4"
INSERT = (
    "INSERT INTO strength_tests (athlete_id, measured_at, {cols}created_at) "
    "VALUES (1, '2026-11-10 07:00:00', {vals}'2026-11-10 07:00:00')"
)


def _health(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("MYCOACH_DB_URL", f"sqlite+aiosqlite:///{db_path}")
    cfg = Config(str(REPO_ROOT / "alembic_health.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic_health"))
    return cfg


def _exec(db_path: Path, sql: str) -> list[tuple]:  # type: ignore[type-arg]
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(sql).fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


def _columns(db_path: Path, table: str) -> set[str]:
    return {r[1] for r in _exec(db_path, f"PRAGMA table_info({table})")}


def _insert(db_path: Path, **values: float) -> None:
    cols = "".join(f"{c}, " for c in values)
    vals = "".join(f"{v}, " for v in values.values())
    _exec(db_path, INSERT.format(cols=cols, vals=vals))


def _migrated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "strength.db"
    monkeypatch.setenv("MYCOACH_DB_URL", f"sqlite+aiosqlite:///{db}")
    migrate.main([])
    return db


def test_upgrade_adds_the_strength_tests_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated(tmp_path, monkeypatch)

    assert _columns(db, "strength_tests") >= {
        "id",
        "athlete_id",
        "measured_at",
        "grip_left_kg",
        "grip_right_kg",
        "dead_hang_s",
        "carry_load_kg",
        "carry_duration_s",
        "note",
        "created_at",
    }
    _insert(db, dead_hang_s=65.0)
    _insert(db, carry_load_kg=64.0, carry_duration_s=60.0)


@pytest.mark.parametrize(
    "values",
    [{}, {"carry_load_kg": 64.0}, {"grip_left_kg": 44.0, "carry_duration_s": 60.0}],
    ids=["no-test", "load-without-duration", "duration-without-load"],
)
def test_an_empty_row_or_a_half_carry_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, values: dict[str, float]
) -> None:
    db = _migrated(tmp_path, monkeypatch)

    with pytest.raises(sqlite3.IntegrityError):
        _insert(db, **values)


def test_downgrade_removes_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = _migrated(tmp_path, monkeypatch)
    cfg = _health(db, monkeypatch)

    command.downgrade(cfg, H206)
    assert _columns(db, "strength_tests") == set()
    command.upgrade(cfg, H207)
    assert "dead_hang_s" in _columns(db, "strength_tests")
