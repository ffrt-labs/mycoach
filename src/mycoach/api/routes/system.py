"""System endpoints — health check, scheduler status, manual job triggers."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mycoach.clock import current_clock
from mycoach.config import get_settings
from mycoach.database import get_db
from mycoach.models.job_run import JobRun
from mycoach.scheduler.scheduler import RUNNERS, describe, dispatch, next_run

router = APIRouter(prefix="/api/system", tags=["system"])


class StatusResponse(BaseModel):
    status: str


class SchedulerJob(BaseModel):
    id: str
    next_run_time: str | None
    trigger: str


class SchedulerStatusResponse(BaseModel):
    running: bool
    timezone: str | None = None
    now: str | None = None
    jobs: list[SchedulerJob]


class TriggerResponse(BaseModel):
    job_id: str
    scheduled_for: str


@router.get("/status", response_model=StatusResponse)
async def system_status() -> StatusResponse:
    return StatusResponse(status="ok")


@router.get("/scheduler", response_model=SchedulerStatusResponse)
async def scheduler_status(request: Request) -> SchedulerStatusResponse:
    """The jobs and when each next comes round, on the athlete's clock (#288).

    ``timezone`` is the zone that clock is on now: home, or a trip's.
    """
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is None:
        return SchedulerStatusResponse(running=False, jobs=[])

    settings = get_settings()
    clock = current_clock()
    now = datetime.now(UTC)
    jobs = []
    for job_id in RUNNERS:
        upcoming = next_run(job_id, settings, clock, now)
        jobs.append(
            SchedulerJob(
                id=job_id,
                next_run_time=upcoming.isoformat() if upcoming else None,
                trigger=describe(job_id, settings),
            )
        )
    return SchedulerStatusResponse(
        running=scheduler.running,
        timezone=clock.zone_at(now).key,
        now=now.isoformat(),
        jobs=jobs,
    )


@router.post(
    "/scheduler/trigger/{job_id}",
    response_model=TriggerResponse,
    status_code=202,
)
async def trigger_scheduler_job(job_id: str, request: Request) -> TriggerResponse:
    """Run a scheduled job now, ahead of its slot, for today on the athlete's clock.

    Starts it on APScheduler's own threadpool, so this returns before the job (an
    LLM call) finishes. A manual run does not stand in for the day's scheduled
    one: the due-check only counts runs from the slot's instant on (``scheduler.due``).

    A 202 means "queued", not "email sent" — jobs skip silently on missing
    preconditions (see ``scheduler/jobs.py``), so the inbox and app logs remain
    the real verification signal. A 409 means that job is already running.
    """
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is None:
        raise HTTPException(
            status_code=503,
            detail="Scheduler is not running (disabled in this environment).",
        )
    if job_id not in RUNNERS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown job '{job_id}'. Valid job ids: {sorted(RUNNERS)}",
        )

    clock = current_clock()
    if not dispatch(scheduler, job_id, clock.today()):
        raise HTTPException(status_code=409, detail=f"'{job_id}' is already running.")
    return TriggerResponse(job_id=job_id, scheduled_for=clock.local().isoformat())


class JobRunEntry(BaseModel):
    started_at: datetime
    duration_ms: int
    status: str
    error: str | None
    skip_reason: str | None
    email_delivered: bool


JOB_LOG_LIMIT = 20


async def recent_job_runs(session: AsyncSession, job_name: str) -> list[JobRun]:
    """A scheduled job's last ``JOB_LOG_LIMIT`` runs, newest first."""
    runs = await session.scalars(
        select(JobRun)
        .where(JobRun.job_name == job_name)
        .order_by(JobRun.started_at.desc())
        .limit(JOB_LOG_LIMIT)
    )
    return list(runs)


@router.get("/jobs/{job_name}/runs", response_model=list[JobRunEntry])
async def job_log(job_name: str, session: AsyncSession = Depends(get_db)) -> list[JobRunEntry]:
    """A scheduled job's recent runs, newest first, as JSON. The job log page
    (``/jobs/{job_name}``) shows the same runs."""
    runs = await recent_job_runs(session, job_name)
    return [
        JobRunEntry(
            started_at=run.started_at,
            duration_ms=run.duration_ms,
            status=run.status,
            error=run.error,
            skip_reason=run.skip_reason,
            email_delivered=run.email_delivered,
        )
        for run in runs
    ]
