"""Body page: log weight and waist, enter height, see the latest readings (ticket #198),
and log Strength tests with a per-test summary (#207)."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.api.defaults import DEFAULT_USER_ID
from mycoach.coaching.athlete import athlete_id_for
from mycoach.coaching.strength import summarize_strength
from mycoach.config import get_settings
from mycoach.database import get_db
from mycoach.localtime import local_now

router = APIRouter(tags=["pages"])

PROTOCOL_HINT = (
    "Morning, after the bathroom, before food. Waist at the navel, end of a normal exhale, "
    "average 2 readings."
)


@router.get("/body", response_class=HTMLResponse)
async def body_page(request: Request, session: AsyncSession = Depends(get_db)) -> HTMLResponse:
    athlete_id = await athlete_id_for(session, DEFAULT_USER_ID)
    measurements = [
        {**m, "measured_at": datetime.fromisoformat(m["measured_at"])}
        for m in await health.list_body_measurements(athlete_id, limit=health.BODY_HISTORY_LIMIT)
    ]
    # Every reading: the summary needs each test's last two, and they come a few a year.
    strength_tests = [
        {**t, "measured_at": datetime.fromisoformat(t["measured_at"])}
        for t in await health.list_strength_tests(athlete_id, limit=None)
    ]
    tz = ZoneInfo(get_settings().timezone)
    now_local = local_now(tz)
    templates: Jinja2Templates = request.app.state.templates
    return templates.TemplateResponse(
        request,
        "body.html",
        {
            "active_page": "body",
            "measurements": measurements,
            "height_cm": await health.get_athlete_height(athlete_id),
            "now_local": now_local.strftime("%Y-%m-%dT%H:%M"),
            "protocol_hint": PROTOCOL_HINT,
            "unpushed": health.UNPUSHED,
            "history_limit": health.BODY_HISTORY_LIMIT,
            "strength": summarize_strength(strength_tests, now=datetime.now(UTC), tz=tz),
            "strength_tests": strength_tests[: health.STRENGTH_HISTORY_LIMIT],
        },
    )
