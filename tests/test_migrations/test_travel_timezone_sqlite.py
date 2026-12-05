"""The trip time zone migration (c288a1b2c3d4, #288) applies, backfills and rolls back."""

import sqlite3
from pathlib import Path

import pytest
from alembic.config import Config

from alembic import command

REPO_ROOT = Path(__file__).resolve().parents[2]
REVISION = "c288a1b2c3d4"
PREVIOUS = "c180a1b2c3d4"
RUN_COLUMNS = {"local_day", "local_week", "timezone"}


def _alembic_config(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("MYCOACH_DB_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setenv("MYCOACH_TIMEZONE", "Australia/Sydney")
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    return cfg


def _columns(db_path: Path, table: str) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    finally:
        conn.close()


def test_upgrade_backfills_each_run_with_its_home_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "tz.db"
    cfg = _alembic_config(db, monkeypatch)
    command.upgrade(cfg, PREVIOUS)
    conn = sqlite3.connect(db)
    # 22:30 UTC on Sunday 24 Aug is 08:30 Monday 25 Aug in Sydney.
    conn.execute(
        "INSERT INTO job_runs (job_name, started_at, duration_ms, status, email_delivered) "
        "VALUES ('daily_briefing', '2025-08-24 22:30:00.000000', 10, 'success', 0)"
    )
    conn.commit()
    conn.close()

    command.upgrade(cfg, REVISION)

    assert _columns(db, "job_runs") >= RUN_COLUMNS
    assert "timezone" in _columns(db, "life_context_episodes")
    conn = sqlite3.connect(db)
    row = conn.execute("SELECT local_day, local_week, timezone FROM job_runs").fetchone()
    conn.close()
    assert row == ("2025-08-25", "2025-08-25", "Australia/Sydney")


def test_downgrade_drops_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "tz.db"
    cfg = _alembic_config(db, monkeypatch)
    command.upgrade(cfg, REVISION)
    command.downgrade(cfg, PREVIOUS)

    assert not RUN_COLUMNS & _columns(db, "job_runs")
    assert "timezone" not in _columns(db, "life_context_episodes")
    assert "tz_shift_hours" in _columns(db, "life_context_episodes")
