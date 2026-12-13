"""add closed_at to life_context_episodes

Revision ID: c289a1b2c3d4
Revises: c288a1b2c3d4
Create Date: 2026-12-13 12:00:00.000000

"Back home" ends a trip today, the journey home being a travel day. ``ended_on`` alone
cannot tell that trip from one planned to end today, so the dashboard kept showing it
as under way. ``closed_at`` records when "Feeling better" or "Back home" was pressed.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from mycoach import db_roles

revision: str = "c289a1b2c3d4"
down_revision: str | Sequence[str] | None = "c288a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _schema() -> str | None:
    return db_roles.COACHING_SCHEMA if op.get_bind().dialect.name == "postgresql" else None


def upgrade() -> None:
    with op.batch_alter_table("life_context_episodes", schema=_schema()) as batch:
        batch.add_column(sa.Column("closed_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("life_context_episodes", schema=_schema()) as batch:
        batch.drop_column("closed_at")
