"""The Grafana views for Body measurements and the HRV band (h206a1b2c3d4) on Postgres (#206).

Skipped unless ``MYCOACH_TEST_PG_URL`` is set (see test_schema_seam_postgres.py, whose
pre-seam fixture and helpers this reuses). Starts from the layout before the revision,
seeds readings and a banded snapshot, upgrades, and reads the views as ``grafana_role``.
"""

import pytest
from alembic.config import Config

from alembic import command
from tests.test_migrations.test_body_hrv_views import NOT_PUBLISHED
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

BEFORE = "h205a1b2c3d4"
H206 = "h206a1b2c3d4"
VIEWS = ("daily_metrics", "activities", "gym_sets")
HRV_BAND = [
    ("hrv_baseline_low", "double precision"),
    ("hrv_baseline_high", "double precision"),
    ("hrv_baseline_low_upper", "double precision"),
]
BODY_COLUMNS = [
    "id", "athlete_id", "user_id", "measured_at", "weight_kg", "waist_cm",
    "height_cm", "waist_to_height", "source", "created_at",
]  # fmt: skip


def _health(url: str, monkeypatch: pytest.MonkeyPatch) -> Config:
    return _cfg("alembic_health.ini", "alembic_health", url, monkeypatch)


def _columns(url: str, view: str) -> list[tuple[str, str]]:
    return [
        (str(r[0]), str(r[1]))
        for r in _rows(
            url,
            "SELECT column_name, data_type FROM information_schema.columns "
            f"WHERE table_schema = 'health_analytics' AND table_name = '{view}' "
            "ORDER BY ordinal_position",
        )
    ]


@pytest.fixture
def before(pg_db: str, monkeypatch: pytest.MonkeyPatch) -> str:  # noqa: F811
    _run(db_bootstrap.run(pg_db, finalize=False))
    command.upgrade(_cfg("alembic.ini", "alembic", pg_db, monkeypatch), "head")
    command.upgrade(_health(pg_db, monkeypatch), BEFORE)
    # Athlete 7 (from the legacy fixture) has a height; athlete 8 has none.
    _sql(
        pg_db,
        "UPDATE health.athletes SET height_cm = 180 WHERE id = 7",
        "INSERT INTO health.athletes (id, created_at) VALUES (8, now())",
        "UPDATE health.daily_health_snapshots SET hrv_baseline_low = 40, "
        "hrv_baseline_high = 60, hrv_baseline_low_upper = 35",
        "INSERT INTO health.body_measurements (athlete_id, measured_at, weight_kg, waist_cm, "
        "note, source, created_at) VALUES "
        "(7, '2024-06-10 07:00', 80.5, 90, 'after holidays', 'manual', now()), "
        "(7, '2024-06-11 07:00', 80.0, NULL, NULL, 'manual', now()), "
        "(8, '2024-06-11 07:00', NULL, 85, NULL, 'manual', now())",
    )
    return pg_db


def test_daily_metrics_keeps_every_column_and_appends_the_hrv_band(
    before: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The #113 additive-only rule: name, position and type of every column survive."""
    published = {view: _columns(before, view) for view in VIEWS}
    command.upgrade(_health(before, monkeypatch), H206)

    assert _columns(before, "daily_metrics") == [*published["daily_metrics"], *HRV_BAND]
    for view in ("activities", "gym_sets"):
        assert _columns(before, view) == published[view], view
    assert _as_role(
        before,
        "grafana_role",
        "SELECT DISTINCT hrv_baseline_low, hrv_baseline_high, hrv_baseline_low_upper "
        "FROM health_analytics.daily_metrics",
    ) == [(40.0, 60.0, 35.0)]


def test_grafana_reads_body_measurements_with_waist_to_height(
    before: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(_health(before, monkeypatch), H206)

    assert [c for c, _ in _columns(before, "body_measurements")] == BODY_COLUMNS
    assert _as_role(
        before,
        "grafana_role",
        "SELECT athlete_id, user_id, weight_kg, waist_cm, height_cm, waist_to_height, source "
        "FROM health_analytics.body_measurements ORDER BY athlete_id, measured_at",
    ) == [
        (7, 7, 80.5, 90.0, 180.0, 0.5, "manual"),
        (7, 7, 80.0, None, 180.0, None, "manual"),
        (8, 8, None, 85.0, None, None, "manual"),
    ]


def test_the_views_publish_no_note_raw_data_or_push_state(
    before: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(_health(before, monkeypatch), H206)

    definitions = " ".join(
        str(r[0])
        for r in _rows(
            before, "SELECT definition FROM pg_views WHERE schemaname = 'health_analytics'"
        )
    )
    for excluded in NOT_PUBLISHED:
        assert excluded not in definitions


def test_the_new_view_belongs_to_health_owner_and_grafana_still_cannot_read_health(
    before: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(_health(before, monkeypatch), H206)

    assert _rows(
        before,
        "SELECT viewname, viewowner FROM pg_views WHERE schemaname = 'health_analytics' ORDER BY 1",
    ) == [
        ("activities", "health_owner"),
        ("body_measurements", "health_owner"),
        ("daily_metrics", "health_owner"),
        ("gym_sets", "health_owner"),
    ]
    for table in ("body_measurements", "athletes", "daily_health_snapshots"):
        with pytest.raises(Exception, match="permission denied"):
            _as_role(before, "grafana_role", f"SELECT * FROM health.{table}")


def test_downgrade_drops_the_new_view_and_restores_daily_metrics(
    before: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    published = _columns(before, "daily_metrics")
    command.upgrade(_health(before, monkeypatch), H206)
    command.downgrade(_health(before, monkeypatch), BEFORE)

    assert _columns(before, "daily_metrics") == published
    assert _columns(before, "body_measurements") == []
    assert _rows(
        before,
        "SELECT viewowner FROM pg_views "
        "WHERE schemaname = 'health_analytics' AND viewname = 'daily_metrics'",
    ) == [("health_owner",)]
    _as_role(before, "grafana_role", "SELECT count(*) FROM health_analytics.daily_metrics")

    command.upgrade(_health(before, monkeypatch), H206)
    assert _columns(before, "daily_metrics") == [*published, *HRV_BAND]
