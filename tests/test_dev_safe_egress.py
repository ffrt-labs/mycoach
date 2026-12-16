"""Dev-safe makes no outbound connection (#295): a seeded app boots, generates today's
briefing and serves the dashboard with every non-loopback connect blocked at the socket."""

import ipaddress
import socket
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import AsyncClient

from mycoach.main import app
from mycoach.tools import seed_dev
from tests.conftest import test_engine
from tests.conftest import test_session as app_session

FAKE_BRIEFING = "Dev-safe briefing from the fake LLM provider"
"""The headline of ``fake_replies/daily_briefing.json``."""


def _is_local(family: int, address: object) -> bool:
    if family == socket.AF_UNIX:
        return True
    host = address[0] if isinstance(address, tuple) else address
    if isinstance(host, bytes):
        host = host.decode()
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(str(host)).is_loopback
    except ValueError:
        return False  # a hostname: resolving it would leave the machine


@pytest.fixture
def blocked_connects(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Every non-loopback ``connect`` / ``connect_ex`` attempt, refused and recorded.

    A lookup of a remote host name counts too: where DNS fails (a sandbox), a client would
    give up before it ever called ``connect``, and the attempt would go unseen.
    """
    # A client behind an HTTP proxy on loopback would reach the world through it unseen,
    # so drop the proxy settings: every client then connects to its real host.
    for scheme in ("http", "https", "all", "ftp", "grpc"):
        for name in (f"{scheme}_proxy", f"{scheme.upper()}_PROXY"):
            monkeypatch.delenv(name, raising=False)
    attempts: list[object] = []
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def getaddrinfo(host: object, *args: object, **kwargs: object) -> object:
        if host is not None and not _is_local(socket.AF_INET, (host, 0)):
            attempts.append(host)
            raise socket.gaierror(f"egress blocked in the test: {host!r}")
        return real_getaddrinfo(host, *args, **kwargs)  # type: ignore[arg-type]

    def connect(sock: socket.socket, address: object) -> None:
        if not _is_local(sock.family, address):
            attempts.append(address)
            raise ConnectionRefusedError(f"egress blocked in the test: {address!r}")
        real_connect(sock, address)  # type: ignore[arg-type]

    def connect_ex(sock: socket.socket, address: object) -> int:
        if not _is_local(sock.family, address):
            attempts.append(address)
            return 111  # ECONNREFUSED
        return real_connect_ex(sock, address)  # type: ignore[arg-type]

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return attempts


@pytest.fixture
async def seeded_dev_safe_app(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    client: AsyncClient,
    blocked_connects: list[object],
) -> AsyncIterator[AsyncClient]:
    """The seeded athlete, then the app booted in dev-safe (its lifespan too) on that DB."""
    for name in ("MYCOACH_OPENROUTER_API_KEY", "MYCOACH_LLM_PROVIDER", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MYCOACH_ENV", "dev-safe")
    monkeypatch.setattr("mycoach.main.engine", test_engine)
    monkeypatch.setattr("mycoach.main.async_session", app_session)
    await seed_dev.seed()
    async with app.router.lifespan_context(app):
        yield client


async def test_a_seeded_dev_safe_app_coaches_without_any_egress(
    seeded_dev_safe_app: AsyncClient, blocked_connects: list[object]
) -> None:
    generated = await seeded_dev_safe_app.post("/api/coaching/today/generate")
    dashboard = await seeded_dev_safe_app.get("/")

    assert generated.status_code == 200, generated.text
    assert dashboard.status_code == 200
    assert FAKE_BRIEFING in dashboard.text
    assert blocked_connects == []


def test_the_guard_catches_an_outbound_connect(blocked_connects: list[object]) -> None:
    """The proof the guard is live: a connect to a public address is refused and counted."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        with pytest.raises(ConnectionRefusedError):
            sock.connect(("203.0.113.1", 443))  # TEST-NET-3, never routed
        assert sock.connect_ex(("203.0.113.1", 443)) != 0
    with pytest.raises(socket.gaierror):
        socket.getaddrinfo("example.com", 443)

    assert blocked_connects == [("203.0.113.1", 443), ("203.0.113.1", 443), "example.com"]
