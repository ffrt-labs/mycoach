"""What dev-safe mode (#301) does at boot, beyond what ``Settings`` refuses.

Whether the app is in dev-safe is ``Settings.dev_safe`` (``mycoach.config``); this
module only prepares the throwaway database so a fresh worktree has someone to coach.
The dev seed (``mycoach.tools.seed_dev``) fills in the rest.
"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from mycoach import health
from mycoach.models.user import User

logger = logging.getLogger(__name__)

DEV_USER_ID = 1  # the single-user app's user (scheduler.weeks.SCHEDULER_USER_ID)


async def ensure_dev_user(session: AsyncSession) -> None:
    """Create user 1 if the database has none: the API and pages all coach user 1.

    Like the profile route, the health side issues the user's Athlete ID first, so a
    sync (``mycoach.tools.seed_dev``'s included) has an athlete to record against.
    """
    if await session.get(User, DEV_USER_ID) is not None:
        return
    athlete_id = await health.issue_athlete(DEV_USER_ID)
    session.add(
        User(
            id=DEV_USER_ID,
            health_athlete_id=athlete_id,
            name="Dev Athlete",
            email="dev-athlete@example.com",
        )
    )
    await session.commit()
    logger.info("Dev-safe: created user %d", DEV_USER_ID)
