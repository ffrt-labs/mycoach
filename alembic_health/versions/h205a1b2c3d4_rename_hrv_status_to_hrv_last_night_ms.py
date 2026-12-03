"""rename daily_health_snapshots.hrv_status to hrv_last_night_ms

Revision ID: h205a1b2c3d4
Revises: h199a1b2c3d4
Create Date: 2026-12-03 12:00:00.000000

Spec #191, ticket #205. The column holds Garmin's ``hrvSummary.lastNightAvg``, last night's
average HRV in ms, not a status (the status word is ``hrv_status_text``). The column is
renamed in place, so every value is kept.

``health_analytics`` is additive-only (#113), so on Postgres ``daily_metrics`` keeps
``hrv_status`` in its original position, now an alias of ``hrv_last_night_ms``, and gains
``hrv_last_night_ms`` as its last column (``CREATE OR REPLACE VIEW`` can only append). The
replace keeps the view's owner and ``grafana_role``'s SELECT. The downgrade has to drop a
column, so it recreates the view as h184a1b2c3d4 left it and restores owner and grant.
"""

from collections.abc import Sequence

from alembic import op
from mycoach import db_roles

revision: str = "h205a1b2c3d4"
down_revision: str | Sequence[str] | None = "h199a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "daily_health_snapshots"
OLD = "hrv_status"
NEW = "hrv_last_night_ms"


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def _daily_metrics(hrv_select: str, appended: Sequence[str] = ()) -> str:
    """``daily_metrics`` as h184a1b2c3d4 defined it, with the HRV select and extra columns."""
    tail = "".join(f", {column}" for column in appended)
    return f"""
        SELECT
            id, athlete_id, athlete_id AS user_id, snapshot_date,
            resting_hr, max_hr, avg_hr,
            {hrv_select}, hrv_7day_avg, hrv_status_text,
            sleep_duration_minutes, sleep_score, sleep_deep_minutes,
            sleep_light_minutes, sleep_rem_minutes, sleep_awake_minutes,
            body_battery_high, body_battery_low, body_battery_morning, avg_stress,
            training_readiness, training_load, training_status, vo2_max,
            recovery_time_hours, load_focus,
            steps, respiration_avg, spo2_avg, intensity_minutes,
            data_source, created_at, updated_at{tail}
        FROM {db_roles.HEALTH_SCHEMA}.{TABLE}
        """


def upgrade() -> None:
    if not _is_postgres():
        with op.batch_alter_table(TABLE) as batch_op:
            batch_op.alter_column(OLD, new_column_name=NEW)
        return

    op.execute(f"ALTER TABLE {db_roles.HEALTH_SCHEMA}.{TABLE} RENAME COLUMN {OLD} TO {NEW}")
    op.execute(
        "CREATE OR REPLACE VIEW health_analytics.daily_metrics AS "
        + _daily_metrics(f"{NEW} AS {OLD}", [NEW])
    )


def downgrade() -> None:
    if not _is_postgres():
        with op.batch_alter_table(TABLE) as batch_op:
            batch_op.alter_column(NEW, new_column_name=OLD)
        return

    op.execute("DROP VIEW health_analytics.daily_metrics")
    op.execute(f"ALTER TABLE {db_roles.HEALTH_SCHEMA}.{TABLE} RENAME COLUMN {NEW} TO {OLD}")
    op.execute("CREATE VIEW health_analytics.daily_metrics AS " + _daily_metrics(OLD))
    op.execute(f"ALTER VIEW health_analytics.daily_metrics OWNER TO {db_roles.HEALTH.owner}")
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'grafana_role') THEN "
        "GRANT SELECT ON health_analytics.daily_metrics TO grafana_role; END IF; END $$"
    )
