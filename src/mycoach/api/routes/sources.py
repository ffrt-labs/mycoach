"""Data source management endpoints — workout import, Garmin sync, merge and status."""

import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.api.defaults import DEFAULT_USER_ID
from mycoach.coaching.athlete import athlete_id_for
from mycoach.coaching.workout_log import log_workouts
from mycoach.database import get_db
from mycoach.schemas.data_source import DataSourceStatus
from mycoach.schemas.workout_import import WorkoutImportBatch
from mycoach.sources.garmin.source import GarminSource

router = APIRouter(prefix="/api/sources", tags=["sources"])
logger = logging.getLogger(__name__)


class GarminSyncResponse(BaseModel):
    activities_created: int
    activities_skipped: int
    activities_merged: int
    health_snapshots_created: int
    health_snapshots_updated: int = 0
    errors: list[str]


class MergeResponse(BaseModel):
    activities_merged: int
    errors: list[str]


class WorkoutImportResponse(BaseModel):
    activities_created: int
    activities_skipped: int
    activities_merged: int
    errors: list[str]


@router.post(
    "/import/workouts",
    response_model=WorkoutImportResponse,
)
async def import_workouts_endpoint(
    batch: WorkoutImportBatch,
    session: AsyncSession = Depends(get_db),
) -> WorkoutImportResponse:
    """Universal workout push endpoint (API-key guarded).

    Accepts a batch of canonical workouts from any external source — the offline
    companion logger, scripts, iOS Shortcuts — deduplicates them, and auto-merges
    with any overlapping Garmin gym activities. Idempotent: re-posting the same
    workouts (matched by external_id, else title+start_time) creates nothing new.
    """
    import_result = await log_workouts(
        session, DEFAULT_USER_ID, batch.to_dataclasses(), source=batch.source
    )

    # Link Garmin onto gym canonical activities (non-destructive; #185).
    merge_result = await health.link_garmin(await athlete_id_for(session, DEFAULT_USER_ID))

    all_errors = list(import_result.errors or [])
    if merge_result.errors:
        all_errors.extend(merge_result.errors)

    return WorkoutImportResponse(
        activities_created=import_result.activities_created,
        activities_skipped=import_result.activities_skipped,
        activities_merged=merge_result.linked,
        errors=all_errors,
    )


@router.post("/sync/garmin", response_model=GarminSyncResponse)
async def sync_garmin(
    session: AsyncSession = Depends(get_db),
    days: int = Query(default=7, ge=1, le=90),
) -> GarminSyncResponse:
    """Trigger a manual Garmin Connect sync.

    Fetches health snapshots and activities for the last N days (default 7).
    Deduplicates against existing data.
    """
    source = GarminSource()

    if not await source.authenticate():
        raise HTTPException(
            status_code=503,
            detail=f"Garmin authentication failed: {source.auth_error}",
        )

    since = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    since = since - timedelta(days=days)

    # Fetch, import, link Garmin onto gym activities (non-destructive; #185) and settle
    # what is due, all on the health side. The events it raised are dispatched by the
    # scheduled sync; a manual sync leaves final coaching to the nightly catch-up scan.
    outcome = await health.sync_garmin(
        await athlete_id_for(session, DEFAULT_USER_ID), source, since=since
    )
    result, merge_result = outcome.result, outcome.link

    all_errors = list(result.errors or [])
    if merge_result.errors:
        all_errors.extend(merge_result.errors)

    return GarminSyncResponse(
        activities_created=result.activities_created,
        activities_skipped=result.activities_skipped,
        activities_merged=merge_result.linked,
        health_snapshots_created=result.health_snapshots_created,
        health_snapshots_updated=result.health_snapshots_updated,
        errors=all_errors,
    )


@router.post("/merge", response_model=MergeResponse)
async def merge_activities(
    session: AsyncSession = Depends(get_db),
) -> MergeResponse:
    """Manually link Garmin activities onto overlapping gym canonical activities.

    Non-destructive (#185): both source records are kept; the Garmin-only canonical
    activity is replaced by a link on the gym one. Re-running is a no-op.
    """
    result = await health.link_garmin(await athlete_id_for(session, DEFAULT_USER_ID))
    return MergeResponse(activities_merged=result.linked, errors=list(result.errors or []))


class SourcesStatusResponse(BaseModel):
    sources: list[DataSourceStatus]


@router.get("/status", response_model=SourcesStatusResponse)
async def get_sources_status(
    session: AsyncSession = Depends(get_db),
) -> SourcesStatusResponse:
    """Get connection status of all data sources.

    Returns the status of each live source (Garmin) based on the data it actually
    delivered. Logger workouts are pushed by the app itself, so they have no entry.
    """
    sources: list[DataSourceStatus] = []

    synced = await health.get_last_sync(await athlete_id_for(session, DEFAULT_USER_ID))

    def _when(value: str | None) -> datetime | None:
        return datetime.fromisoformat(value) if value else None

    garmin_last_sync = _when(synced["garmin"])
    sources.append(
        DataSourceStatus(
            source_type="garmin",
            enabled=True,
            sync_status="ok" if garmin_last_sync else "never",
            last_sync_at=garmin_last_sync,
        )
    )

    return SourcesStatusResponse(sources=sources)
