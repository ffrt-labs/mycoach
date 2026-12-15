"""The logger PWA, in Chromium, served by the app on its own origin (#309).

The logger's promise is the gym with no signal: the service worker keeps the shell, a
session logged offline waits in IndexedDB, and coming back online pushes it to the app.
Offline is Playwright's network emulation (``context.set_offline``). What reached the app
is read back through its own API, not from the logger's screen.
"""

import re
from typing import Any

import httpx
import pytest
from playwright.sync_api import BrowserContext, Page, expect

SESSIONS = """() => new Promise((resolve, reject) => {
    const open = indexedDB.open("mycoach-logger", 1);
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
        const all = open.result.transaction("sessions").objectStore("sessions").getAll();
        all.onsuccess = () => { open.result.close(); resolve(all.result); };
        all.onerror = () => reject(all.error);
    };
})"""
"""The logger's stored sessions, straight from its IndexedDB."""


@pytest.fixture(autouse=True)
def _online(page: Page) -> None:
    """Chromium's own idea of online, before any emulation: with no network interface but
    loopback (a sandbox, a container with networking off) it starts offline, never fires
    ``online``, and the logger never syncs. Say so rather than fail on a sync."""
    if not page.evaluate("navigator.onLine"):
        pytest.fail(
            "Chromium reports navigator.onLine false before any emulation: this machine "
            "has no network interface but loopback. Run the logger e2e tests where it has one."
        )


def _install(page: Page) -> None:
    """Open the logger online and wait until its service worker controls the page."""
    page.goto("/logger")
    script = page.evaluate("navigator.serviceWorker.ready.then(r => r.active.scriptURL)")
    assert script.endswith("/logger/sw.js")
    page.wait_for_function("navigator.serviceWorker.controller !== null")


def _chip(page: Page) -> Any:
    return page.locator("#sync-chip-text")


def test_the_service_worker_serves_the_shell_offline(context: BrowserContext, page: Page) -> None:
    _install(page)

    context.set_offline(True)
    response = page.reload()

    assert response is not None and response.from_service_worker
    expect(page.get_by_role("heading", name="Train")).to_be_visible()
    expect(_chip(page)).to_have_text("Offline")


def test_a_session_logged_offline_waits_and_syncs_on_reconnect(
    context: BrowserContext, page: Page, api: httpx.Client
) -> None:
    _install(page)
    context.set_offline(True)
    page.reload()
    expect(_chip(page)).to_have_text("Offline")

    page.get_by_role("button", name=re.compile(r"^＋ Start (empty )?session$")).click()
    page.get_by_role("button", name="＋ Exercise").click()
    page.get_by_placeholder("e.g. Bench Press").fill("Barbell Squat")
    page.get_by_role("button", name="Add exercise").click()
    page.get_by_label("Weight in kg").fill("100")
    page.get_by_label("Reps").fill("5")
    page.get_by_role("button", name="Finish").click()
    page.get_by_role("button", name="Save session").click()

    # Queued: saved on the phone, not on the app.
    expect(_chip(page)).to_have_text("1 to sync · offline")
    [queued] = page.evaluate(SESSIONS)
    assert queued["end_time"] and queued["synced"] is False
    assert api.get(f"/api/activities/{queued['id']}").status_code == 404

    context.set_offline(False)

    expect(_chip(page)).to_have_text("All synced")
    [synced] = page.evaluate(SESSIONS)
    assert synced["id"] == queued["id"] and synced["synced"] is True
    stored = api.get(f"/api/activities/{queued['id']}")
    assert stored.status_code == 200
    activity = stored.json()
    assert activity["sport"] == "gym"
    assert "logger" in activity["sources"]
    assert [(d["exercise_title"], d["weight_kg"], d["reps"]) for d in activity["gym_details"]] == [
        ("Barbell Squat", 100.0, 5)
    ]
