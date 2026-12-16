"""The main pages, in Chromium, against the seeded dev-safe app (#309).

Each test looks for what the seed put there (``mycoach.tools.seed_dev``): the athlete's
routine, availability, Garmin and Logger history and the fake provider's coaching. Only
what holds on any day is asserted: the seed is 30 days ending today, so which weekday
today is and the day's numbers vary.
"""

import re

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, expect

from e2e.app.conftest import Offsite


def test_the_browser_reaches_the_app_and_nothing_else(page: Page, offsite: Offsite) -> None:
    page.goto("/")
    expect(page.get_by_text("Today's readiness")).to_be_visible()

    # The pages' CDN scripts and web fonts were asked for, and refused.
    assert {"cdn.tailwindcss.com", "unpkg.com", "fonts.googleapis.com"} <= offsite.hosts()
    with pytest.raises(PlaywrightError, match="ERR_BLOCKED_BY_CLIENT"):
        page.goto("https://example.com/")


def test_the_dashboard_shows_the_seeded_health_and_generates_todays_briefing(
    page: Page,
) -> None:
    page.goto("/")

    expect(page.get_by_text("Today's readiness")).to_be_visible()
    # Seven days of synced Garmin health: the averages need the seeded snapshots.
    expect(page.get_by_text(re.compile(r"^HRV · 7d \d+$"))).to_be_visible()
    expect(page.get_by_text(re.compile(r"^Resting HR · 7d \d+$"))).to_be_visible()
    expect(page.get_by_text(re.compile(r"^Sleep · \d+h \d+m$"))).to_be_visible()
    expect(page.get_by_text("Awaiting briefing")).to_be_visible()

    page.get_by_role("button", name="Generate briefing").click()

    # The page reloads itself with the fake provider's briefing in place.
    expect(
        page.get_by_text("Dev-safe briefing from the fake LLM provider", exact=False)
    ).to_be_visible()
    expect(page.get_by_text("Easy Zone 2 ride")).to_be_visible()
    expect(page.get_by_text("Awaiting briefing")).to_have_count(0)


def test_history_lists_the_seeded_sessions_and_last_weeks_recap(page: Page) -> None:
    page.goto("/history")

    expect(page.get_by_role("heading", name="History")).to_be_visible()
    # Logger gym sessions with their performed sets (several per lift: the seed's, not
    # one the logger test may have synced today), and the Garmin cardio.
    for lift in ("Barbell Bench Press - Medium Grip", "Barbell Squat"):
        lift_sets = page.locator("div.text-sm", has=page.get_by_text(lift, exact=True))
        seeded = lift_sets.filter(has_text=re.compile(r"—\s+\d+\.\dkg x \d+,"))
        expect(seeded.first).to_be_visible()
    for garmin in ("Synthetic Pool Swim", "Synthetic Easy Run", "Synthetic Long Run"):
        expect(page.get_by_text(garmin, exact=True).first).to_be_visible()
    expect(page.get_by_text("Dev-safe weekly recap from the fake LLM provider")).to_be_visible()


def test_an_insight_opens_from_history_with_the_seeded_analysis(page: Page) -> None:
    page.goto("/history")
    # The latest gym session's post-workout analysis (the seed's last coaching run).
    analysis = page.locator(".analysis-panel", has=page.get_by_text("Canned dev-safe analysis."))
    analysis.get_by_role("link", name="Full analysis →").click()

    expect(page).to_have_url(re.compile(r"/insights/\d+$"))
    expect(page.get_by_text("Canned dev-safe analysis.").first).to_be_visible()


def test_the_plan_shows_this_weeks_seeded_sessions(page: Page) -> None:
    page.goto("/plan")

    expect(page.get_by_role("heading", name="Weekly Plan")).to_be_visible()
    expect(
        page.get_by_text("Dev-safe plan from the fake LLM provider", exact=False)
    ).to_be_visible()
    # The routine's two gym days, on the seeded availability's gym days, with their lifts.
    for lift, prescription in (
        ("Barbell Bench Press - Medium Grip", "4 sets x 6-8"),
        ("Barbell Squat", "4 sets x 4-6"),
    ):
        row = page.locator("div.flex-1", has=page.get_by_text(lift, exact=True)).first
        expect(row).to_contain_text(prescription)
    expect(page.get_by_text("Rest day")).to_have_count(2)


def test_the_routine_page_holds_the_seeded_split(page: Page) -> None:
    page.goto("/routine")

    expect(page.locator("#routine-name")).to_have_value("Dev upper/lower")
    expect(page.locator(".day-name")).to_have_count(2)
    expect(page.locator(".day-name").nth(0)).to_have_value("Upper")
    expect(page.locator(".day-name").nth(1)).to_have_value("Lower")
    lower = page.locator(".routine-day").nth(1).locator(".ex-name")
    for i, lift in enumerate(("Barbell Squat", "Barbell Deadlift", "Leg Press", "Dumbbell Lunges")):
        expect(lower.nth(i)).to_have_value(lift)


SEEDED_AVAILABILITY = {0: "gym", 1: "swimming", 2: "running", 3: "gym", 5: "running"}
"""seed_dev.DEFAULT_AVAILABILITY, written out: Friday and Sunday are rest days."""


def test_availability_starts_from_the_seeded_standing_week(page: Page) -> None:
    page.goto("/availability")

    expect(page.get_by_role("heading", name="Set Availability")).to_be_visible()
    for day in range(7):
        toggle = page.locator(f'input[name="day_{day}_enabled"]')
        if day in SEEDED_AVAILABILITY:
            expect(toggle).to_be_checked()
            expect(page.locator(f'select[name="day_{day}_sport"]')).to_have_value(
                SEEDED_AVAILABILITY[day]
            )
        else:
            expect(toggle).not_to_be_checked()
