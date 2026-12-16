"""Run one scheduler job to completion and print what happened (#305).

    MYCOACH_ENV=dev-safe python -m mycoach.tools.run_job <job id> [--day YYYY-MM-DD]
    make run-job JOB=<job id> [DAY=YYYY-MM-DD]

The scheduler's trigger endpoint is fire-and-forget (202), and in dev-safe there is no
scheduler at all. This runs the job's body in the foreground, through the same
``_record_run`` the scheduler uses (so it writes its ``job_runs`` row as usual), then
prints one JSON object: the job's status, its skip reason or error, every run it
recorded, the coaching insights it wrote and the outbox emails it produced.

It refuses to run outside dev-safe: the jobs sync Garmin, call the LLM and send email,
and only dev-safe guarantees those are fakes and the outbox.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Coroutine
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

# Only the environment check is imported up front. Everything that builds ``Settings``
# or the database engine is imported inside the functions, so ``main`` refuses outside
# dev-safe before a ``.env`` is read or a database is opened.
from mycoach.config import dev_safe_requested

EXIT_SUCCESS = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_SKIPPED = 3
EXIT_REFUSED = 4
"""Exit codes: 0 the job succeeded, 1 it failed, 2 bad arguments or an unknown job id
(argparse's own code), 3 it skipped on purpose (the reason is printed), 4 refused because
MYCOACH_ENV is not dev-safe."""

JOB_IDS = ("daily_briefing", "garmin_sync", "post_workout_analysis", "weekly_plan", "weekly_recap")
"""Every job id the scheduler registers (``scheduler.RUNNERS``)."""

Body = Callable[[date | None], Coroutine[Any, Any, None]]


def _bodies() -> dict[str, Body]:
    """What each job id runs: the body the scheduler's runner records."""
    from mycoach.scheduler import jobs

    return {
        "garmin_sync": lambda day: jobs._scheduled_garmin_sync(),
        # One briefing attempt, not the poll: the poll's window would make the run depend
        # on the time of day, and a poll that decides nothing is due records nothing.
        "daily_briefing": jobs._daily_briefing,
        "post_workout_analysis": lambda day: jobs._post_workout_analysis(),
        "weekly_plan": jobs._weekly_plan,
        "weekly_recap": jobs._weekly_recap,
    }


class RunJobRefusedError(RuntimeError):
    """``run_job`` was asked to run outside dev-safe."""


@dataclass
class RecordedRun:
    job: str
    status: str
    skip_reason: str | None
    error: str | None
    email_delivered: bool
    duration_ms: int


@dataclass
class JobResult:
    job: str
    status: str
    """``success``, ``skipped`` or ``failed``: the run recorded under ``job``."""
    skip_reason: str | None = None
    error: str | None = None
    runs: list[RecordedRun] = field(default_factory=list)
    """Every run recorded, in order: a job can record another (the Garmin login alert)."""
    insights: list[str] = field(default_factory=list)
    """The coaching insights written, as ``<type> #<id>``."""
    outbox: list[str] = field(default_factory=list)
    """The outbox files written, by name."""

    @property
    def exit_code(self) -> int:
        return {"success": EXIT_SUCCESS, "skipped": EXIT_SKIPPED}.get(self.status, EXIT_FAILED)


def _outbox_files(outbox_dir: Path) -> set[str]:
    return {p.name for p in outbox_dir.glob("*.html")} if outbox_dir.is_dir() else set()


async def run_job(job: str, day: date | None = None) -> JobResult:
    """Run ``job`` for local ``day`` (today on the athlete's clock by default) and report."""
    from sqlalchemy import func, select

    from mycoach.config import get_settings
    from mycoach.models.coaching import CoachingInsight
    from mycoach.models.job_run import JobRun
    from mycoach.scheduler import jobs

    settings = get_settings()
    if not settings.dev_safe:
        raise RunJobRefusedError(
            f"run_job only runs in dev-safe (MYCOACH_ENV is {settings.env!r}): the jobs "
            "would sync Garmin, call the LLM and send real email"
        )
    bodies = _bodies()
    if job not in bodies:
        raise KeyError(job)
    outbox_dir = Path(settings.email_outbox_dir)
    outbox_before = _outbox_files(outbox_dir)
    async with jobs.async_session() as session:
        last_run = await session.scalar(select(func.max(JobRun.id))) or 0
        last_insight = await session.scalar(select(func.max(CoachingInsight.id))) or 0

    await jobs._record_run(job, bodies[job](day), day)

    async with jobs.async_session() as session:
        rows = (
            await session.scalars(select(JobRun).where(JobRun.id > last_run).order_by(JobRun.id))
        ).all()
        insights = (
            await session.scalars(
                select(CoachingInsight)
                .where(CoachingInsight.id > last_insight)
                .order_by(CoachingInsight.id)
            )
        ).all()
    runs = [
        RecordedRun(
            job=r.job_name,
            status=r.status,
            skip_reason=r.skip_reason,
            error=r.error,
            email_delivered=r.email_delivered,
            duration_ms=r.duration_ms,
        )
        for r in rows
    ]
    own = next((r for r in reversed(runs) if r.job == job), None)
    return JobResult(
        job=job,
        status=own.status if own else "failed",
        skip_reason=own.skip_reason if own else None,
        error=own.error if own else f"{job} recorded no run",
        runs=runs,
        insights=[f"{i.insight_type} #{i.id}" for i in insights],
        outbox=sorted(_outbox_files(outbox_dir) - outbox_before),
    )


async def _create_and_run(job: str, day: date | None) -> JobResult:
    import mycoach.models  # noqa: F401 - register every table before create_all
    from mycoach import database

    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)
    try:
        return await run_job(job, day)
    finally:
        await database.engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m mycoach.tools.run_job",
        description="Run one scheduler job to completion in dev-safe and print its result.",
        epilog="Exit codes: 0 success, 1 failed, 2 bad arguments or unknown job id, "
        "3 skipped on purpose (reason printed), 4 refused (MYCOACH_ENV is not dev-safe).",
    )
    parser.add_argument("job", choices=JOB_IDS, help="the job id")
    parser.add_argument(
        "--day",
        type=date.fromisoformat,
        help="the athlete's local day to run for (YYYY-MM-DD); default today",
    )
    args = parser.parse_args(argv)
    if not dev_safe_requested():
        print(
            f"Refusing to run {args.job}: run_job only runs in dev-safe "
            f"(MYCOACH_ENV=dev-safe), where Garmin, the LLM and email are fakes. "
            f"Use make run-job JOB={args.job}.",
            file=sys.stderr,
        )
        return EXIT_REFUSED
    result = asyncio.run(_create_and_run(args.job, args.day))
    print(json.dumps(asdict(result), indent=2))
    return result.exit_code


__all__ = ["JOB_IDS", "JobResult", "RunJobRefusedError", "main", "run_job"]

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
