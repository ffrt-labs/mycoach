import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

import mycoach.models  # noqa: F401 — register all models with Base.metadata
from mycoach import health
from mycoach.api.error_handlers import register_error_handlers
from mycoach.api.pages.availability import router as availability_page_router
from mycoach.api.pages.body import router as body_page_router
from mycoach.api.pages.dashboard import router as dashboard_router
from mycoach.api.pages.history import router as history_router
from mycoach.api.pages.insights import router as insights_page_router
from mycoach.api.pages.job_log import router as job_log_page_router
from mycoach.api.pages.logger import router as logger_page_router
from mycoach.api.pages.mesocycles import router as mesocycles_page_router
from mycoach.api.pages.plan import router as plan_router
from mycoach.api.pages.routine import router as routine_page_router
from mycoach.api.pages.sport_profiles import router as sport_profiles_page_router
from mycoach.api.routes.activities import router as activities_router
from mycoach.api.routes.availability import router as availability_router
from mycoach.api.routes.body import router as body_router
from mycoach.api.routes.coaching import router as coaching_router
from mycoach.api.routes.credentials import router as credentials_router
from mycoach.api.routes.email_preferences import router as email_prefs_router
from mycoach.api.routes.health import router as health_router
from mycoach.api.routes.life_context import router as life_context_router
from mycoach.api.routes.logger import router as logger_router
from mycoach.api.routes.mesocycles import router as mesocycles_router
from mycoach.api.routes.plans import router as plans_router
from mycoach.api.routes.profile import router as profile_router
from mycoach.api.routes.routines import router as routines_router
from mycoach.api.routes.sources import router as sources_router
from mycoach.api.routes.sport_profiles import router as sport_profiles_router
from mycoach.api.routes.system import router as system_router
from mycoach.clock import current_clock, refresh_clock, zone_choices
from mycoach.config import announce_email_config, get_settings
from mycoach.database import Base, async_session, engine
from mycoach.dev_safe import ensure_dev_user
from mycoach.email.coach_notes import PAGE_COPY
from mycoach.logging_config import setup_logging
from mycoach.observability.tracing import announce_langfuse_config, shutdown_tracer
from mycoach.scheduler.scheduler import create_scheduler

_BASE_DIR = Path(__file__).resolve().parent

logger = logging.getLogger(__name__)
_request_logger = logging.getLogger("mycoach.access")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Logs every HTTP request with method, path, status, and duration."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        start = time.monotonic()
        response = await call_next(request)
        duration_ms = round((time.monotonic() - start) * 1000, 1)
        _request_logger.info(
            "%s %s %d (%.1fms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Create tables on startup (dev convenience; Alembic for production)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Mirror the exercise catalogue into health.exercises (FK target of performed sets).
    await health.sync_exercise_catalogue()

    # The athlete's clock, from the trips with a time zone (#288): the pages read it
    # before the scheduler's first tick would refresh it.
    settings = get_settings()
    async with async_session() as session:
        if settings.dev_safe:
            await ensure_dev_user(session)
        await refresh_clock(session)

    # Start the background scheduler, except in tests and in dev-safe (#301), where
    # nothing may sync Garmin or send email on its own.
    scheduler = None
    if settings.dev_safe:
        logger.warning("DEV-SAFE MODE: fakes only, the background scheduler is off")
    elif settings.env != "test":
        scheduler = create_scheduler(settings)
        scheduler.start()
        app.state.scheduler = scheduler
        logger.info("Background scheduler started")

    yield

    if scheduler is not None:
        scheduler.shutdown(wait=False)
        logger.info("Background scheduler stopped")
    # After the scheduler, so a finished job's spans are in the flush.
    await asyncio.to_thread(shutdown_tracer)
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    announce_email_config(settings)
    announce_langfuse_config(settings)
    app = FastAPI(
        title="MyCoach",
        version="0.1.0",
        debug=settings.debug,
        lifespan=lifespan,
    )

    # Request logging middleware
    app.add_middleware(RequestLoggingMiddleware)

    # CORS for the standalone logger origin, once split out (settings.logger_origin
    # set). The logger sends no cookies or credentials, so credentials stay disabled —
    # pinning to the exact origin is what actually matters here, not credential support.
    if settings.logger_origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[settings.logger_origin],
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Content-Type"],
        )

    # Global error handlers
    register_error_handlers(app)

    # Static files + Jinja2 templates
    app.mount("/static", StaticFiles(directory=_BASE_DIR / "static"), name="static")

    def _grafana_link(request: Request) -> dict[str, str]:
        """The base layout's Grafana nav link, so no page handler passes it (#211).

        A context processor, not an env global, because it reads the setting per
        request, the way the logger redirect does.
        """
        return {"grafana_url": get_settings().grafana_url}

    templates = Jinja2Templates(
        directory=_BASE_DIR / "templates", context_processors=[_grafana_link]
    )

    def _localtime(value: datetime) -> datetime:
        """A naive-UTC or aware datetime on the athlete's clock at that instant (#288):
        home time, or the time zone of the trip they were on."""
        return current_clock().local(value)

    def _localstamp(value: datetime, fmt: str) -> str:
        """``value`` formatted on the athlete's clock at that instant, with a zone tag
        (" JST") when that wasn't home time."""
        clock = current_clock()
        return clock.local(value).strftime(fmt) + clock.zone_tag(value)

    templates.env.filters["localtime"] = _localtime
    templates.env.filters["localstamp"] = _localstamp
    # The trip time-zone picker's options, with today's offsets (#288).
    templates.env.globals["zone_choices"] = lambda: zone_choices(current_clock().today())
    # The pages' lines for an insight without Coach notes to show (#249, #244).
    templates.env.globals["copy"] = PAGE_COPY
    app.state.templates = templates

    # API routes (JSON)
    app.include_router(activities_router)
    app.include_router(availability_router)
    app.include_router(body_router)
    app.include_router(coaching_router)
    app.include_router(credentials_router)
    app.include_router(email_prefs_router)
    app.include_router(health_router)
    app.include_router(life_context_router)
    app.include_router(logger_router)
    app.include_router(mesocycles_router)
    app.include_router(plans_router)
    app.include_router(profile_router)
    app.include_router(routines_router)
    app.include_router(sources_router)
    app.include_router(sport_profiles_router)
    app.include_router(system_router)

    # Page routes (HTML)
    app.include_router(availability_page_router)
    app.include_router(body_page_router)
    app.include_router(dashboard_router)
    app.include_router(history_router)
    app.include_router(insights_page_router)
    app.include_router(job_log_page_router)
    app.include_router(logger_page_router)
    app.include_router(plan_router)
    app.include_router(routine_page_router)
    app.include_router(mesocycles_page_router)
    app.include_router(sport_profiles_page_router)

    return app


app = create_app()
