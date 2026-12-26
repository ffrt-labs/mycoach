"""The dashboard's "Feeling ill?" question (#319)."""

from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from mycoach.clock import current_clock
from mycoach.models.health import DailyHealthSnapshot
from mycoach.models.life_context import LifeContextEpisode
from mycoach.models.user import User
from tests.conftest import test_session as db_session


async def _seed(*, ill: bool = False, **last_night: Any) -> str:
    today = current_clock().today()
    async with db_session() as session:
        session.add(User(id=1, email="a@example.com", name="A"))
        await session.flush()
        for i in range(30):
            usual = {"resting_hr": 50, "hrv_last_night_ms": 60, "hrv_baseline_low_upper": 45}
            session.add(
                DailyHealthSnapshot(
                    user_id=1,
                    snapshot_date=today - timedelta(days=i),
                    data_source="garmin",
                    **(usual | (last_night if i == 0 else {})),
                )
            )
        if ill:
            session.add(
                LifeContextEpisode(user_id=1, kind="illness", severity="mild", started_on=today)
            )
        await session.commit()
    return today.isoformat()


OFF = {"resting_hr": 60, "hrv_last_night_ms": 40}


async def test_it_asks_above_the_briefing_and_opens_the_prefilled_form(client: AsyncClient) -> None:
    today = await _seed(**OFF)
    html = (await client.get("/")).text
    assert 'id="vitals-question"' in html
    assert html.index("Feeling ill?") < html.index("Awaiting briefing")
    link = f"/?log=illness&from={today}"
    assert link in html.replace("&amp;", "&")

    form = (await client.get(link)).text
    assert f'name="started_on" value="{today}"' in form
    assert 'name="ended_on" value=' not in form


@pytest.mark.parametrize(("ill", "last_night"), [(False, {}), (True, OFF)])
async def test_it_stays_quiet_on_a_usual_morning_or_once_ill(
    client: AsyncClient, ill: bool, last_night: dict[str, Any]
) -> None:
    await _seed(ill=ill, **last_night)
    assert 'id="vitals-question"' not in (await client.get("/")).text
