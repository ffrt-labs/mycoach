"""Synthetic, deterministic Garmin Connect payloads for dev-safe (#303) and the dev seed.

Every value is made up: nothing here comes from a real Garmin account. The payloads have
the shapes ``GarminClient`` returns and ``mappers.map_health_snapshot`` / ``map_activity``
read, so synthetic data goes through the same mapping and import as a real sync.

Each day is a pure function of its date (a ``random.Random`` seeded with the date), so
the same day always gives the same data, whatever "today" is and however often it runs.
"""

import math
import random
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

SYNTHETIC_ACTIVITY_ID_BASE = 9_000_000_000
"""Synthetic activity ids start here, far above the ids Garmin hands out today."""

SYNTHETIC_DEVICE_NAME = "Synthetic Forerunner"

# Weekday (Monday = 0) -> the cardio done that day: (typeKey, name, start "HH:MM", minutes).
# It follows the dev seed's standing availability (``seed_dev.DEFAULT_AVAILABILITY``): swim
# on Tuesday, run on Wednesday and Saturday. The gym days, Monday and Thursday, come from the
# Logger, so the watch records no strength session there.
WEEKLY_CARDIO: dict[int, tuple[str, str, str, int]] = {
    1: ("lap_swimming", "Synthetic Pool Swim", "07:00", 45),
    2: ("running", "Synthetic Easy Run", "07:30", 40),
    5: ("running", "Synthetic Long Run", "09:00", 75),
}


@dataclass(frozen=True)
class SyntheticGarminDay:
    """One day of raw Garmin responses, one field per ``GarminClient`` health getter."""

    stats: dict[str, Any]
    sleep: dict[str, Any]
    hrv: dict[str, Any]
    stress: dict[str, Any]
    body_battery: list[dict[str, Any]]
    training_readiness: dict[str, Any]
    training_status: dict[str, Any]
    max_metrics: list[dict[str, Any]]
    respiration: dict[str, Any]
    spo2: dict[str, Any]


def _rng(day: date, salt: int = 0) -> random.Random:
    return random.Random(day.toordinal() * 31 + salt)


def synthetic_garmin_day(day: date) -> SyntheticGarminDay:
    """The synthetic Garmin health responses for ``day``: the same every time."""
    rng = _rng(day)
    # A slow two-week wave, so trends and baselines have something to show.
    wave = math.sin(day.toordinal() * 2 * math.pi / 14)

    resting_hr = round(52 - 2 * wave + rng.uniform(-1.5, 1.5))
    hrv = round(58 + 6 * wave + rng.uniform(-4, 4), 1)
    sleep_minutes = round(450 + 25 * wave + rng.uniform(-30, 30))
    deep, rem, awake = round(sleep_minutes * 0.18), round(sleep_minutes * 0.22), rng.randint(10, 35)
    light = sleep_minutes - deep - rem
    sleep_score = max(40, min(95, round(76 + 8 * wave + rng.uniform(-6, 6))))
    body_battery_wake = max(30, min(100, round(70 + 12 * wave + rng.uniform(-8, 8))))
    trained = day.weekday() in WEEKLY_CARDIO

    return SyntheticGarminDay(
        stats={
            "calendarDate": day.isoformat(),
            "restingHeartRate": resting_hr,
            "maxHeartRate": 165 if trained else 120 + rng.randint(0, 15),
            "averageHeartRate": resting_hr + 15,
            "totalSteps": rng.randint(9000, 14000) if trained else rng.randint(5000, 9000),
            "intensityMinutes": rng.randint(30, 70) if trained else rng.randint(0, 20),
            "bodyBatteryAtWakeTime": body_battery_wake,
        },
        sleep={
            "dailySleepDTO": {
                "calendarDate": day.isoformat(),
                "sleepTimeSeconds": sleep_minutes * 60,
                "sleepScores": {"overall": {"value": sleep_score}},
                "deepSleepSeconds": deep * 60,
                "lightSleepSeconds": light * 60,
                "remSleepSeconds": rem * 60,
                "awakeSleepSeconds": awake * 60,
            }
        },
        hrv={
            "hrvSummary": {
                "calendarDate": day.isoformat(),
                "lastNightAvg": hrv,
                "weeklyAvg": round(58 + 3 * wave, 1),
                "status": "BALANCED",
                "baseline": {"lowUpper": 48.0, "balancedLow": 52.0, "balancedUpper": 66.0},
            }
        },
        stress={"avgStressLevel": rng.randint(20, 40)},
        body_battery=[
            {"date": day.isoformat(), "charged": body_battery_wake, "drained": rng.randint(40, 65)}
        ],
        training_readiness={"score": max(20, min(95, round(65 + 15 * wave + rng.uniform(-8, 8))))},
        training_status={
            "trainingLoad": round(300 + 40 * wave + rng.uniform(-20, 20), 1),
            "trainingStatus": "PRODUCTIVE",
            "mostRecentTrainingLoadBalance": {
                "metricsTrainingLoadBalanceDTOMap": {
                    "synthetic-device": {
                        "primaryTrainingDevice": True,
                        "monthlyLoadAerobicLow": 420,
                        "monthlyLoadAerobicHigh": 380,
                        "monthlyLoadAnaerobic": 110,
                        "trainingBalanceFeedbackPhrase": "BALANCED",
                        "monthlyLoadAerobicLowTargetMin": 300,
                        "monthlyLoadAerobicLowTargetMax": 600,
                        "monthlyLoadAerobicHighTargetMin": 250,
                        "monthlyLoadAerobicHighTargetMax": 500,
                        "monthlyLoadAnaerobicTargetMin": 50,
                        "monthlyLoadAnaerobicTargetMax": 200,
                    }
                }
            },
        },
        max_metrics=[{"generic": {"calendarDate": day.isoformat(), "vo2MaxValue": 51.0}}],
        respiration={
            "avgWakingRespirationValue": round(14.5 + rng.uniform(-0.8, 0.8), 1),
            # Whole breaths, as Garmin sends it. Not drawn from ``rng``, so every other
            # synthetic value stays what it was.
            "avgSleepRespirationValue": 13.0 + day.toordinal() % 2,
        },
        spo2={"averageSpO2": round(96.5 + rng.uniform(-1, 1), 1)},
    )


def _activity(day: date) -> dict[str, Any] | None:
    planned = WEEKLY_CARDIO.get(day.weekday())
    if planned is None:
        return None
    type_key, name, start, minutes = planned
    rng = _rng(day, salt=1)
    seconds = float(minutes * 60 + rng.randint(-180, 180))
    activity: dict[str, Any] = {
        "activityId": SYNTHETIC_ACTIVITY_ID_BASE + day.toordinal(),
        "activityName": name,
        "activityType": {"typeKey": type_key},
        "startTimeLocal": f"{day.isoformat()}T{start}:00",
        "duration": seconds,
        "movingDuration": seconds * 0.95,
        "averageHR": rng.randint(125, 150),
        "maxHR": rng.randint(155, 175),
        "calories": round(seconds / 60 * rng.uniform(7, 10)),
        "aerobicTrainingEffect": round(rng.uniform(2.5, 3.8), 1),
        "anaerobicTrainingEffect": round(rng.uniform(0.5, 2.5), 1),
        "activityTrainingLoad": round(rng.uniform(50, 140), 1),
        "hrTimeInZone_1": seconds * 0.1,
        "hrTimeInZone_2": seconds * 0.45,
        "hrTimeInZone_3": seconds * 0.3,
        "hrTimeInZone_4": seconds * 0.12,
        "hrTimeInZone_5": seconds * 0.03,
    }
    if type_key == "lap_swimming":
        activity |= {
            "distance": float(rng.randint(16, 26) * 100),
            "averageSwimCadenceInStrokesPerMinute": rng.randint(28, 34),
            "averageSwolf": float(rng.randint(38, 46)),
            "avgStrokes": float(rng.randint(14, 18)),
            "fastestSplit_100": float(rng.randint(95, 115)),
        }
    elif type_key == "running":
        distance = seconds * rng.uniform(2.6, 3.0)
        activity |= {
            "distance": round(distance, 1),
            "averageSpeed": round(distance / seconds, 3),
            "averageRunningCadenceInStepsPerMinute": rng.randint(160, 175),
        }
    return activity


def synthetic_garmin_activities(start: date, end: date) -> list[dict[str, Any]]:
    """The synthetic Garmin activities from ``start`` to ``end`` inclusive, oldest first.

    Shaped like ``GarminClient.get_activities_by_date``. Each id is fixed by its day, so
    importing the same days twice finds the activities already there.
    """
    activities = []
    day = start
    while day <= end:
        activity = _activity(day)
        if activity is not None:
            activities.append(activity)
        day += timedelta(days=1)
    return activities
