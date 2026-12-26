from datetime import date, datetime

from sqlalchemy import Float, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from mycoach.database import HEALTH_SCHEMA, Base


class DailyHealthSnapshot(Base):
    __tablename__ = "daily_health_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "athlete_id",
            "snapshot_date",
            "data_source",
            name="uq_daily_health_snapshots_user_date_source",
        ),
        {"schema": HEALTH_SCHEMA},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Athlete ID, see Activity.user_id.
    user_id: Mapped[int] = mapped_column("athlete_id")
    snapshot_date: Mapped[date] = mapped_column()

    # Heart rate
    resting_hr: Mapped[int | None] = mapped_column(default=None)
    max_hr: Mapped[int | None] = mapped_column(default=None)
    avg_hr: Mapped[int | None] = mapped_column(default=None)

    # HRV
    hrv_last_night_ms: Mapped[float | None] = mapped_column(Float, default=None)
    hrv_7day_avg: Mapped[float | None] = mapped_column(Float, default=None)
    hrv_status_text: Mapped[str | None] = mapped_column(
        String(50), default=None
    )  # BALANCED, UNBALANCED, LOW
    # Garmin's personal baseline band for the 7-day avg (hrvSummary.baseline):
    # balancedLow..balancedUpper is "Balanced"; below lowUpper is "Low" (#197).
    hrv_baseline_low: Mapped[float | None] = mapped_column(Float, default=None)
    hrv_baseline_high: Mapped[float | None] = mapped_column(Float, default=None)
    hrv_baseline_low_upper: Mapped[float | None] = mapped_column(Float, default=None)

    # Sleep
    sleep_duration_minutes: Mapped[int | None] = mapped_column(default=None)
    sleep_score: Mapped[int | None] = mapped_column(default=None)
    sleep_deep_minutes: Mapped[int | None] = mapped_column(default=None)
    sleep_light_minutes: Mapped[int | None] = mapped_column(default=None)
    sleep_rem_minutes: Mapped[int | None] = mapped_column(default=None)
    sleep_awake_minutes: Mapped[int | None] = mapped_column(default=None)

    # Body Battery & Stress
    body_battery_high: Mapped[int | None] = mapped_column(default=None)
    body_battery_low: Mapped[int | None] = mapped_column(default=None)
    body_battery_morning: Mapped[int | None] = mapped_column(default=None)
    avg_stress: Mapped[int | None] = mapped_column(default=None)

    # Training metrics
    training_readiness: Mapped[int | None] = mapped_column(default=None)
    training_load: Mapped[float | None] = mapped_column(Float, default=None)
    training_status: Mapped[str | None] = mapped_column(
        String(50), default=None
    )  # productive, maintaining, detraining, etc.
    vo2_max: Mapped[float | None] = mapped_column(Float, default=None)
    recovery_time_hours: Mapped[float | None] = mapped_column(Float, default=None)
    load_focus: Mapped[str | None] = mapped_column(Text, default=None)  # JSON

    # Other
    steps: Mapped[int | None] = mapped_column(default=None)
    # The *waking* average (avgWakingRespirationValue), despite its name.
    respiration_avg: Mapped[float | None] = mapped_column(Float, default=None)
    # Breaths/min asleep (avgSleepRespirationValue), what the Vitals check reads (#318).
    sleep_respiration_avg: Mapped[float | None] = mapped_column(Float, default=None)
    spo2_avg: Mapped[float | None] = mapped_column(Float, default=None)
    intensity_minutes: Mapped[int | None] = mapped_column(default=None)

    # Raw data for debugging
    raw_data: Mapped[str | None] = mapped_column(Text, default=None)  # JSON blob

    data_source: Mapped[str] = mapped_column(String(50), default="garmin")
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    # Bumped on every sync touch, including ones that leave every field unchanged —
    # this is what "last synced" is measured from, not created_at.
    updated_at: Mapped[datetime | None] = mapped_column(default=None)
