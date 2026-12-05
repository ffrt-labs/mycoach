from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mycoach.models.life_context import Equipment, IllnessSeverity


class IllnessCreate(BaseModel):
    """The dashboard's "Feeling unwell" check-in, possibly told after the fact (#236).

    ``started_on`` defaults to today and may not be later. ``ended_on`` is the last
    ill day of an illness that is over, so at most yesterday; omit it while still ill.
    The today-relative bounds are checked by the route, which knows the local day.
    """

    severity: IllnessSeverity
    note: str | None = Field(default=None, max_length=500)
    started_on: date | None = None
    ended_on: date | None = None

    @model_validator(mode="after")
    def _ends_after_starting(self) -> "IllnessCreate":
        if (
            self.started_on is not None
            and self.ended_on is not None
            and self.ended_on < self.started_on
        ):
            raise ValueError("An illness cannot end before it starts")
        return self


class TravelCreate(BaseModel):
    """The dashboard's "Travelling" form (#221). A trip may be entered in advance.

    ``started_on`` defaults to today; ``ended_on`` is the expected last travel day,
    optional. ``timezone`` is the destination's IANA zone (#288), None for home time;
    the trip's shift from home is derived from it, never typed.
    """

    started_on: date | None = None
    ended_on: date | None = None
    equipment: Equipment
    timezone: str | None = Field(default=None, max_length=64)
    no_training: bool = False
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _returns_after_leaving(self) -> "TravelCreate":
        if (
            self.started_on is not None
            and self.ended_on is not None
            and self.ended_on < self.started_on
        ):
            raise ValueError("A trip cannot end before it starts")
        return self


class EpisodeUpdate(BaseModel):
    """Edit an episode while it is open; omitted fields stay as they are.

    ``severity`` is illness only; ``equipment``, ``timezone`` (null: home time),
    ``no_training`` and ``ended_on`` (the expected return) are travel only.
    """

    severity: IllnessSeverity | None = None
    note: str | None = Field(default=None, max_length=500)
    equipment: Equipment | None = None
    timezone: str | None = Field(default=None, max_length=64)
    no_training: bool | None = None
    ended_on: date | None = None


class EpisodeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    started_on: date
    ended_on: date | None
    note: str | None
    severity: str | None
    equipment: str | None = None
    timezone: str | None = None
    tz_shift_hours: float | None = None
    """Read-only: derived from ``timezone`` (#288), or as typed on an older trip."""
    no_training: bool | None = None
