"""Sleeping breathing rate on daily health snapshots

Revision ID: h318a1b2c3d4
Revises: h207a1b2c3d4
Create Date: 2026-12-26 12:00:00.000000

Ticket #318 (docs/research/health-metrics.md section 7). ``sleep_respiration_avg`` holds
Garmin's ``respiration.avgSleepRespirationValue``, the overnight reading the Vitals check
compares with its baseline. ``respiration_avg`` is untouched: it holds the waking average.

Nullable, and backfilled from the raw Garmin response each snapshot stores in ``raw_data``.
The JSON is parsed in Python so the backfill is the same on SQLite and Postgres; a missing,
unparsable or non-positive value stays NULL. The parsing is inlined (not imported from the
mapper) so this revision keeps meaning what it meant when the mapper changes.

The ``health_analytics`` views list their columns explicitly, so they are untouched.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from mycoach import db_roles

revision: str = "h318a1b2c3d4"
down_revision: str | Sequence[str] | None = "h207a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "daily_health_snapshots"
COLUMN = "sleep_respiration_avg"


def _schema() -> str | None:
    pg = op.get_bind().dialect.name == "postgresql"
    return db_roles.HEALTH_SCHEMA if pg else None


def sleeping_rate_from_raw(raw_data: str | None) -> float | None:
    """The sleeping breathing rate in a stored raw payload, None when it has none."""
    try:
        raw = json.loads(raw_data) if raw_data else None
    except ValueError:
        return None
    respiration = raw.get("respiration") if isinstance(raw, dict) else None
    value = respiration.get("avgSleepRespirationValue") if isinstance(respiration, dict) else None
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        return None
    return float(value)


def upgrade() -> None:
    schema = _schema()
    with op.batch_alter_table(TABLE, schema=schema) as batch_op:
        batch_op.add_column(sa.Column(COLUMN, sa.Float(), nullable=True))

    snapshots = sa.table(
        TABLE,
        sa.column("id", sa.Integer()),
        sa.column("raw_data", sa.Text()),
        sa.column(COLUMN, sa.Float()),
        schema=schema,
    )
    bind = op.get_bind()
    rows = bind.execute(
        sa.select(snapshots.c.id, snapshots.c.raw_data).where(snapshots.c.raw_data.is_not(None))
    ).all()
    for row in rows:
        rate = sleeping_rate_from_raw(row.raw_data)
        if rate is not None:
            bind.execute(snapshots.update().where(snapshots.c.id == row.id).values({COLUMN: rate}))


def downgrade() -> None:
    with op.batch_alter_table(TABLE, schema=_schema()) as batch_op:
        batch_op.drop_column(COLUMN)
