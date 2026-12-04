"""The desktop nav links out to the Grafana dashboard when one is configured (#211)."""

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio

_GRAFANA = "https://grafana.example.test/d/abc123/mycoach?orgId=1&refresh=5m"


@pytest.mark.parametrize("path", ["/", "/history", "/body"])
async def test_base_layout_pages_link_to_grafana_in_a_new_tab(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setenv("MYCOACH_GRAFANA_URL", _GRAFANA)

    resp = await client.get(path)

    assert resp.status_code == 200
    # The URL goes out exactly as configured (only HTML-escaped).
    href = _GRAFANA.replace("&", "&amp;")
    assert f'<a href="{href}" target="_blank" rel="noopener noreferrer"' in resp.text
    assert ">Grafana</a>" in resp.text


@pytest.mark.parametrize("value", [None, "", "   "])
async def test_no_grafana_link_without_a_configured_url(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv("MYCOACH_GRAFANA_URL", raising=False)
    else:
        monkeypatch.setenv("MYCOACH_GRAFANA_URL", value)

    resp = await client.get("/")

    assert resp.status_code == 200
    assert "Grafana" not in resp.text
