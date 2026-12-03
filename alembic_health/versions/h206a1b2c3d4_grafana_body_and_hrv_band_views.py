"""Grafana views for Body measurements and the HRV baseline band

Revision ID: h206a1b2c3d4
Revises: h205a1b2c3d4
Create Date: 2026-12-03 16:00:00.000000

Spec #191, ticket #206. Publishes the data #197 and #198 added through ``health_analytics``:

* ``daily_metrics`` gains ``hrv_baseline_low``, ``hrv_baseline_high`` and
  ``hrv_baseline_low_upper`` as its last columns. ``CREATE OR REPLACE VIEW`` can only
  append, so every column it already published keeps its name, position and type (the
  additive-only rule of #113), and the view keeps its owner and ``grafana_role``'s SELECT.
* ``body_measurements`` is new: one row per reading, with the athlete's ``height_cm`` and
  ``waist_to_height`` (``waist_cm / height_cm``; NULL without a waist or a height). Height is
  stored once, so every row uses the current one. The free-text ``note`` and the Garmin
  push columns (#199) are not published: they are not Observed health facts.

Postgres-only: on SQLite there is no ``health_analytics`` schema and this is a no-op. The
downgrade has to drop columns, so it recreates ``daily_metrics`` as h205a1b2c3d4 left it
and restores owner and grant.
"""

from collections.abc import Sequence

from alembic import op
from mycoach import db_roles

revision: str = "h206a1b2c3d4"
down_revision: str | Sequence[str] | None = "h205a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ANALYTICS = db_roles.ANALYTICS_SCHEMA
HEALTH = db_roles.HEALTH_SCHEMA
HRV_BAND = ("hrv_baseline_low", "hrv_baseline_high", "hrv_baseline_low_upper")


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def _daily_metrics(appended: Sequence[str] = ()) -> str:
    """``daily_metrics`` as h205a1b2c3d4 defined it, with extra columns appended."""
    tail = "".join(f", {column}" for column in appended)
    return f"""
        SELECT
            id, athlete_id, athlete_id AS user_id, snapshot_date,
            resting_hr, max_hr, avg_hr,
            hrv_last_night_ms AS hrv_status, hrv_7day_avg, hrv_status_text,
            sleep_duration_minutes, sleep_score, sleep_deep_minutes,
            sleep_light_minutes, sleep_rem_minutes, sleep_awake_minutes,
            body_battery_high, body_battery_low, body_battery_morning, avg_stress,
            training_readiness, training_load, training_status, vo2_max,
            recovery_time_hours, load_focus,
            steps, respiration_avg, spo2_avg, intensity_minutes,
            data_source, created_at, updated_at, hrv_last_night_ms{tail}
        FROM {HEALTH}.daily_health_snapshots
        """


BODY_MEASUREMENTS = f"""
    SELECT
        b.id, b.athlete_id, b.athlete_id AS user_id, b.measured_at,
        b.weight_kg, b.waist_cm, a.height_cm,
        b.waist_cm / NULLIF(a.height_cm, 0) AS waist_to_height,
        b.source, b.created_at
    FROM {HEALTH}.body_measurements b LEFT JOIN {HEALTH}.athletes a ON a.id = b.athlete_id
    """


def _own_and_grant(view: str) -> None:
    op.execute(f"ALTER VIEW {ANALYTICS}.{view} OWNER TO {db_roles.HEALTH.owner}")
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'grafana_role') THEN "
        f"GRANT SELECT ON {ANALYTICS}.{view} TO grafana_role; END IF; END $$"
    )


def upgrade() -> None:
    if not _is_postgres():
        return

    op.execute(f"CREATE OR REPLACE VIEW {ANALYTICS}.daily_metrics AS " + _daily_metrics(HRV_BAND))
    op.execute(f"CREATE VIEW {ANALYTICS}.body_measurements AS " + BODY_MEASUREMENTS)
    _own_and_grant("body_measurements")


def downgrade() -> None:
    if not _is_postgres():
        return

    op.execute(f"DROP VIEW {ANALYTICS}.body_measurements")
    op.execute(f"DROP VIEW {ANALYTICS}.daily_metrics")
    op.execute(f"CREATE VIEW {ANALYTICS}.daily_metrics AS " + _daily_metrics())
    _own_and_grant("daily_metrics")
