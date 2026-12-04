"""strength tests

Revision ID: h207a1b2c3d4
Revises: h206a1b2c3d4
Create Date: 2026-12-04 12:00:00.000000

Spec #191, ticket #207 (docs/research/health-metrics.md row 7). ``strength_tests``: one row
per reading the athlete enters on the Body page, with any of grip left/right in kg, dead
hang in seconds and a farmer's carry (load in kg with its duration in seconds), an optional
note and ``measured_at`` in UTC. CHECKs refuse a row with no test and a carry load without
its duration (or the reverse). No foreign key to ``athletes``, like every other health
table.

Purely additive: no backfill, and no ``health_analytics`` view publishes it yet.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from mycoach import db_roles

revision: str = "h207a1b2c3d4"
down_revision: str | Sequence[str] | None = "h206a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX = "ix_strength_tests_athlete_measured_at"


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    pg = _is_postgres()
    schema = db_roles.HEALTH_SCHEMA if pg else None

    op.create_table(
        "strength_tests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("athlete_id", sa.Integer(), nullable=False),
        sa.Column("measured_at", sa.DateTime(), nullable=False),
        sa.Column("grip_left_kg", sa.Float(), nullable=True),
        sa.Column("grip_right_kg", sa.Float(), nullable=True),
        sa.Column("dead_hang_s", sa.Float(), nullable=True),
        sa.Column("carry_load_kg", sa.Float(), nullable=True),
        sa.Column("carry_duration_s", sa.Float(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "grip_left_kg IS NOT NULL OR grip_right_kg IS NOT NULL OR dead_hang_s IS NOT NULL "
            "OR carry_load_kg IS NOT NULL",
            name="ck_strength_tests_at_least_one_test",
        ),
        sa.CheckConstraint(
            "(carry_load_kg IS NULL) = (carry_duration_s IS NULL)",
            name="ck_strength_tests_carry_pair",
        ),
        schema=schema,
    )
    op.create_index(INDEX, "strength_tests", ["athlete_id", "measured_at"], schema=schema)

    if pg:
        for statement in db_roles.finalize_schema_statements(db_roles.HEALTH):
            op.execute(statement)


def downgrade() -> None:
    schema = db_roles.HEALTH_SCHEMA if _is_postgres() else None
    op.drop_index(INDEX, table_name="strength_tests", schema=schema)
    op.drop_table("strength_tests", schema=schema)
