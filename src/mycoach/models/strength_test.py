from datetime import datetime

from sqlalchemy import CheckConstraint, Float, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from mycoach.database import HEALTH_SCHEMA, Base

AT_LEAST_ONE_TEST = (
    "grip_left_kg IS NOT NULL OR grip_right_kg IS NOT NULL OR dead_hang_s IS NOT NULL "
    "OR carry_load_kg IS NOT NULL"
)
CARRY_LOAD_WITH_DURATION = "(carry_load_kg IS NULL) = (carry_duration_s IS NULL)"


class StrengthTest(Base):
    """A grip, dead hang and/or farmer's carry reading the athlete entered (ticket #207).

    An Observed health fact entered manually on the Body page; the health side is its
    source of truth and issues its ID. Garmin can't measure these, so nothing goes to or
    comes from it. Every test is optional, but a reading holds at least one, and a carry is
    a load together with how long it was held. ``measured_at`` is UTC.
    """

    __tablename__ = "strength_tests"
    __table_args__ = (
        CheckConstraint(AT_LEAST_ONE_TEST, name="ck_strength_tests_at_least_one_test"),
        CheckConstraint(CARRY_LOAD_WITH_DURATION, name="ck_strength_tests_carry_pair"),
        Index("ix_strength_tests_athlete_measured_at", "athlete_id", "measured_at"),
        {"schema": HEALTH_SCHEMA},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    athlete_id: Mapped[int]
    measured_at: Mapped[datetime]
    grip_left_kg: Mapped[float | None] = mapped_column(Float, default=None)
    grip_right_kg: Mapped[float | None] = mapped_column(Float, default=None)
    dead_hang_s: Mapped[float | None] = mapped_column(Float, default=None)
    carry_load_kg: Mapped[float | None] = mapped_column(Float, default=None)
    carry_duration_s: Mapped[float | None] = mapped_column(Float, default=None)
    note: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
