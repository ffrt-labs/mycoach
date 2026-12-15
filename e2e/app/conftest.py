"""The app under test for the page and logger e2e suites (#309).

Once per session: a dev-safe app on a free port of 127.0.0.1, against a throwaway SQLite
database the seed (``mycoach.tools.seed_dev.seed``) filled with the synthetic athlete
(``serve.py``). Its environment is rebuilt from scratch: no ``MYCOACH_*`` setting and no
credential leaks in from the shell, and ``MYCOACH_LOGGER_ORIGIN`` is blank, so the logger
PWA is served by the app itself, on the same origin.

Each test gets a fresh browser context (its own service workers, caches and IndexedDB)
whose network reaches the app and nothing else: any other request is aborted and listed in
``offsite``, and Chromium resolves no host name at all, so even a request that slipped
past the route (a service worker's) could not leave the machine.
"""

import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import Browser, BrowserContext, Page, expect, sync_playwright

from mycoach.config import REAL_CREDENTIALS

SERVE = Path(__file__).resolve().parent / "serve.py"

BOOT_TIMEOUT_S = 120
"""Seeding (30 days, coached once by the fake provider) and startup, on a slow runner."""

expect.set_options(timeout=15_000)

LAUNCH_ARGS = [
    # No DNS: a host name never resolves, so only the app's 127.0.0.1 is reachable.
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
]


@dataclass
class App:
    url: str
    """``http://127.0.0.1:<port>``: an IP literal, a secure context for service workers."""
    log: Path

    def log_tail(self, lines: int = 40) -> str:
        return "\n".join(self.log.read_text(errors="replace").splitlines()[-lines:])


def _app_env(tmp: Path) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("MYCOACH_") and k not in REAL_CREDENTIALS.values()
    }
    env.update(
        MYCOACH_ENV="dev-safe",
        MYCOACH_DB_URL=f"sqlite+aiosqlite:///{tmp / 'app.db'}",
        MYCOACH_EMAIL_OUTBOX_DIR=str(tmp / "outbox"),
        MYCOACH_LOGGER_ORIGIN="",
    )
    return env


@pytest.fixture(scope="session")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    tmp = tmp_path_factory.mktemp("e2e-app")
    log = tmp / "server.log"
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(64)
    url = f"http://127.0.0.1:{listener.getsockname()[1]}"
    with log.open("wb") as out:
        process = subprocess.Popen(
            [sys.executable, str(SERVE), str(listener.fileno())],
            cwd=tmp,
            env=_app_env(tmp),
            stdout=out,
            stderr=subprocess.STDOUT,
            pass_fds=[listener.fileno()],
        )
    # The app holds the socket now; if it dies, connections are refused, not left hanging.
    listener.close()
    served = App(url=url, log=log)
    try:
        # Waits in the listen backlog until the seed is in and the app has started.
        status = httpx.get(f"{url}/api/system/status", timeout=BOOT_TIMEOUT_S)
        if status.status_code != 200:
            pytest.fail(f"The e2e app answered {status.status_code}:\n{served.log_tail()}")
        yield served
    except httpx.HTTPError as e:
        pytest.fail(f"The e2e app did not start ({e!r}):\n{served.log_tail()}")
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@pytest.fixture
def api(app: App) -> Iterator[httpx.Client]:
    """The app's JSON API, from the test (not the browser): the ground truth to check
    what a page did against."""
    with httpx.Client(base_url=app.url, timeout=30) as client:
        yield client


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        try:
            chromium = playwright.chromium.launch(args=LAUNCH_ARGS)
        except Exception as e:  # noqa: BLE001 — the e2e suite needs its browser: fail, never skip
            pytest.fail(
                f"No Chromium for Playwright ({e}). Run `uv run playwright install "
                "--only-shell chromium` once."
            )
        yield chromium
        chromium.close()


@dataclass
class Offsite:
    """Requests the browser tried to make anywhere but the app: all were aborted."""

    urls: list[str] = field(default_factory=list)

    def hosts(self) -> set[str]:
        return {httpx.URL(u).host for u in self.urls}


@pytest.fixture
def offsite() -> Offsite:
    return Offsite()


@pytest.fixture
def context(browser: Browser, app: App, offsite: Offsite) -> Iterator[BrowserContext]:
    ctx = browser.new_context(
        base_url=app.url,
        locale="en-GB",
        timezone_id="Europe/London",
        service_workers="allow",
    )

    def guard(route: Any) -> None:
        url = route.request.url
        if url == app.url or url.startswith(f"{app.url}/"):
            route.continue_()
        else:
            offsite.urls.append(url)
            route.abort("blockedbyclient")

    ctx.route("**/*", guard)
    yield ctx
    ctx.close()


@pytest.fixture
def page(context: BrowserContext) -> Page:
    return context.new_page()
