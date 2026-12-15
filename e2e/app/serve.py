"""Seed a fresh dev-safe database, then serve the app on a socket the caller opened (#309).

    MYCOACH_ENV=dev-safe MYCOACH_DB_URL=... python e2e/app/serve.py <fd>

The e2e conftest starts this in a subprocess of its own (the app reads its settings once,
at import) after binding a free port itself and handing the listening socket down as
``<fd>``. A request made before the app is ready waits in the socket's backlog instead of
being refused, so nothing has to poll for the port, and the port can't be taken by
someone else between choosing it and serving on it.
"""

import asyncio
import socket
import sys

import uvicorn


async def _seed() -> None:
    import mycoach.models  # noqa: F401 - register every table before create_all
    from mycoach import database
    from mycoach.tools.seed_dev import seed

    async with database.engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)
    try:
        print(f"Seeded: {await seed()}", flush=True)
    finally:
        # The app's lifespan runs on another event loop: no pooled connection may cross.
        await database.engine.dispose()


def main(fd: int) -> None:
    from mycoach.config import get_settings

    if not get_settings().dev_safe:
        sys.exit("The e2e app only runs in dev-safe (MYCOACH_ENV=dev-safe).")
    asyncio.run(_seed())
    sock = socket.socket(fileno=fd)
    config = uvicorn.Config("mycoach.main:app", lifespan="on", log_level="info")
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main(int(sys.argv[1]))
