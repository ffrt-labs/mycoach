"""The Vitals replay's read-only guard on Postgres, the engine it runs against (#317).

Skipped unless ``MYCOACH_TEST_PG_URL`` is set, like the other ``*_postgres`` tests. It only
uses a temporary table, so it needs no database of its own.
"""

import os

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from mycoach.tools.replay_vitals import make_read_only

PG_URL = os.environ.get("MYCOACH_TEST_PG_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="MYCOACH_TEST_PG_URL not set")


async def test_postgres_refuses_a_write_in_every_transaction() -> None:
    assert PG_URL is not None
    engine = create_async_engine(PG_URL)
    make_read_only(engine)
    try:
        for _ in range(2):  # a pooled connection's second transaction is guarded too
            async with engine.connect() as conn:
                assert (await conn.execute(text("SELECT 1"))).scalar() == 1
                with pytest.raises(DBAPIError, match="read-only transaction"):
                    await conn.execute(text("CREATE TABLE replay_vitals_guard (x INTEGER)"))
    finally:
        await engine.dispose()
