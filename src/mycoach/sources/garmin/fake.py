"""A Garmin Connect client that serves synthetic data, for dev-safe mode (#303).

``GarminSource`` uses it whenever ``Settings.dev_safe`` is on, so the sync endpoint and
the sync job import synthetic data through the real mappers. It never logs in, never
opens the token store and never touches the network: ``connect`` only says yes, and
each getter answers from ``synthetic``.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from garminconnect import Garmin  # type: ignore[import-untyped]

from mycoach.sources.garmin.client import GarminClient
from mycoach.sources.garmin.synthetic import (
    SYNTHETIC_DEVICE_NAME,
    synthetic_garmin_activities,
    synthetic_garmin_day,
)


class FakeGarminClient(GarminClient):
    """``GarminClient``'s interface, answered with synthetic data and no Garmin account."""

    def __init__(self) -> None:
        # No GarminAuth: there are no credentials or token store to point at.
        self._api = None
        self.last_error: str | None = None

    def connect(self) -> bool:
        self.last_error = None
        return True

    @property
    def api(self) -> Garmin:
        raise RuntimeError("the fake Garmin client has no Garmin Connect account behind it")

    def get_stats(self, day: date) -> dict[str, Any]:
        return synthetic_garmin_day(day).stats

    def get_heart_rates(self, day: date) -> dict[str, Any]:
        stats = synthetic_garmin_day(day).stats
        return {"calendarDate": day.isoformat(), "restingHeartRate": stats["restingHeartRate"]}

    def get_hrv_data(self, day: date) -> dict[str, Any]:
        return synthetic_garmin_day(day).hrv

    def get_sleep_data(self, day: date) -> dict[str, Any]:
        return synthetic_garmin_day(day).sleep

    def get_stress_data(self, day: date) -> dict[str, Any]:
        return synthetic_garmin_day(day).stress

    def get_body_battery(self, start: date, end: date) -> list[dict[str, Any]]:
        days = (end - start).days + 1
        return [
            entry
            for offset in range(max(days, 0))
            for entry in synthetic_garmin_day(start + timedelta(days=offset)).body_battery
        ]

    def get_training_readiness(self, day: date) -> dict[str, Any]:
        return synthetic_garmin_day(day).training_readiness

    def get_training_status(self, day: date) -> dict[str, Any]:
        return synthetic_garmin_day(day).training_status

    def get_max_metrics(self, day: date) -> list[dict[str, Any]]:  # type: ignore[override]
        return synthetic_garmin_day(day).max_metrics

    def get_respiration_data(self, day: date) -> dict[str, Any]:
        return synthetic_garmin_day(day).respiration

    def get_spo2_data(self, day: date) -> dict[str, Any]:
        return synthetic_garmin_day(day).spo2

    def get_device_last_used(self) -> dict[str, Any]:
        """The synthetic watch uploaded an hour ago, as it always has."""
        uploaded = datetime.now(UTC) - timedelta(hours=1)
        return {
            "lastUsedDeviceName": SYNTHETIC_DEVICE_NAME,
            "lastUsedDeviceUploadTime": int(uploaded.timestamp() * 1000),
        }

    def get_activities_by_date(self, start: date, end: date) -> list[dict[str, Any]]:
        return synthetic_garmin_activities(start, end)
