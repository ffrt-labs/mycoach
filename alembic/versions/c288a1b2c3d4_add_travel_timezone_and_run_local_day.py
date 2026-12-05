"""add a trip's time zone and each job run's local day

Revision ID: c288a1b2c3d4
Revises: c180a1b2c3d4
Create Date: 2026-12-04 12:00:00.000000

Ticket #288. A Travel episode gets an IANA ``timezone``: while it runs, the athlete's
clock (send times, "today") is the destination's. Its ``tz_shift_hours`` is then derived;
trips stored before this keep theirs and stay on home time.

``job_runs`` records, at the start of each run, the ``local_day`` it counted for, the
``local_week`` (that day's Monday) and the ``timezone`` it ran on, so a later trip edit
cannot move a past run onto another day. Existing rows are backfilled from
``started_at`` on the home zone, which is what they ran on.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from alembic import op
from mycoach import db_roles
from mycoach.config import get_settings

revision: str = "c288a1b2c3d4"
down_revision: str | Sequence[str] | None = "c180a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUN_COLUMNS = ("local_day", "local_week", "timezone")


def _schema() -> str | None:
    return db_roles.COACHING_SCHEMA if op.get_bind().dialect.name == "postgresql" else None


def upgrade() -> None:
    schema = _schema()
    with op.batch_alter_table("life_context_episodes", schema=schema) as batch:
        batch.add_column(sa.Column("timezone", sa.String(length=64), nullable=True))
    with op.batch_alter_table("job_runs", schema=schema) as batch:
        batch.add_column(sa.Column("local_day", sa.Date(), nullable=True))
        batch.add_column(sa.Column("local_week", sa.Date(), nullable=True))
        batch.add_column(sa.Column("timezone", sa.String(length=64), nullable=True))
        batch.create_index("ix_job_runs_job_name_local_day", ["job_name", "local_day"])

    home = get_settings().timezone
    zone = ZoneInfo(home)
    runs = sa.table(
        "job_runs",
        sa.column("id", sa.Integer),
        sa.column("started_at", sa.DateTime),
        sa.column("local_day", sa.Date),
        sa.column("local_week", sa.Date),
        sa.column("timezone", sa.String),
        schema=schema,
    )
    bind = op.get_bind()
    for run_id, started_at in bind.execute(sa.select(runs.c.id, runs.c.started_at)).all():
        if isinstance(started_at, str):
            started_at = datetime.fromisoformat(started_at)
        day = started_at.replace(tzinfo=UTC).astimezone(zone).date()
        bind.execute(
            runs.update()
            .where(runs.c.id == run_id)
            .values(
                local_day=day,
                local_week=day - timedelta(days=day.weekday()),
                timezone=home,
            )
        )


def downgrade() -> None:
    schema = _schema()
    with op.batch_alter_table("job_runs", schema=schema) as batch:
        batch.drop_index("ix_job_runs_job_name_local_day")
        for column in reversed(RUN_COLUMNS):
            batch.drop_column(column)
    with op.batch_alter_table("life_context_episodes", schema=schema) as batch:
        batch.drop_column("timezone")
