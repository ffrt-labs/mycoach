from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from mycoach.health import STRENGTH_TEST_LIMITS, GarminPushStatus


class BodyMeasurementCreate(BaseModel):
    """One Body page entry. ``measured_at`` is local wall time (the form's datetime-local),
    or aware; omitted means now."""

    measured_at: datetime | None = None
    weight_kg: float | None = Field(default=None, gt=20, lt=400)
    waist_cm: float | None = Field(default=None, gt=30, lt=250)
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _weight_or_waist(self) -> "BodyMeasurementCreate":
        if self.weight_kg is None and self.waist_cm is None:
            raise ValueError("Enter a weight or a waist (or both)")
        return self


class BodyMeasurementRead(BaseModel):
    id: int
    measured_at: datetime
    """UTC."""
    weight_kg: float | None
    waist_cm: float | None
    note: str | None
    source: str
    garmin_push_status: GarminPushStatus | None = None
    """None for a waist-only reading (never pushed)."""


class HeightUpdate(BaseModel):
    height_cm: float = Field(gt=100, lt=250)


class HeightRead(BaseModel):
    height_cm: float | None


def _strength_field(name: str) -> Any:
    """An optional test value above 0 and at most its health-side limit."""
    return Field(default=None, gt=0, le=STRENGTH_TEST_LIMITS[name])


class StrengthTestCreate(BaseModel):
    """One Strength test reading (ticket #207). ``measured_at`` is local wall time, or aware;
    omitted means now. Bounds refuse a typo, not a weak or strong athlete."""

    measured_at: datetime | None = None
    grip_left_kg: float | None = _strength_field("grip_left_kg")
    grip_right_kg: float | None = _strength_field("grip_right_kg")
    dead_hang_s: float | None = _strength_field("dead_hang_s")
    carry_load_kg: float | None = _strength_field("carry_load_kg")
    carry_duration_s: float | None = _strength_field("carry_duration_s")
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _a_test_and_a_whole_carry(self) -> "StrengthTestCreate":
        if (self.carry_load_kg is None) != (self.carry_duration_s is None):
            raise ValueError("A carry needs both its load and its duration")
        tests = (self.grip_left_kg, self.grip_right_kg, self.dead_hang_s, self.carry_load_kg)
        if all(v is None for v in tests):
            raise ValueError("Enter at least one test: grip, dead hang or carry")
        return self


class StrengthTestRead(BaseModel):
    id: int
    measured_at: datetime
    """UTC."""
    grip_left_kg: float | None
    grip_right_kg: float | None
    dead_hang_s: float | None
    carry_load_kg: float | None
    carry_duration_s: float | None
    note: str | None
