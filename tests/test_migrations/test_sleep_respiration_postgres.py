"""The sleeping breathing rate migration (h318a1b2c3d4) on a real Postgres (#318).

Skipped unless ``MYCOACH_TEST_PG_URL`` is set (see test_schema_seam_postgres.py, whose
pre-seam fixture and helpers this reuses).
"""

import json

import pytest

from alembic import command
from tests.test_migrations.test_hrv_baseline_postgres import _health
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

WITH_RATE = json.dumps({"respiration": {"avgSleepRespirationValue": 13}})


def test_the_rate_is_backfilled_and_readable_by_the_runtime_role(
    pg_db: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _run(db_bootstrap.run(pg_db, finalize=False))
    command.upgrade(_cfg("alembic.ini", "alembic", pg_db, monkeypatch), "head")
    command.upgrade(_health(pg_db, monkeypatch), "h207a1b2c3d4")
    _sql(
        pg_db,
        "INSERT INTO health.daily_health_snapshots (athlete_id, snapshot_date, data_source, "
        f"raw_data, created_at) VALUES (7, '2026-06-11', 'garmin', '{WITH_RATE}', now()), "
        "(7, '2026-06-12', 'garmin', 'not json', now())",
    )

    command.upgrade(_health(pg_db, monkeypatch), "h318a1b2c3d4")

    query = (
        "SELECT snapshot_date::text, sleep_respiration_avg FROM health.daily_health_snapshots "
        "WHERE snapshot_date >= '2026-01-01' ORDER BY snapshot_date"
    )
    assert _rows(pg_db, query) == [("2026-06-11", 13.0), ("2026-06-12", None)]
    assert _as_role(pg_db, "health_role", query) == [("2026-06-11", 13.0), ("2026-06-12", None)]
