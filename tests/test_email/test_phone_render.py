"""The 4 coaching emails rendered in a browser at the Gmail app's width (#276).

The Gmail email area on the reporter's phone is 344 CSS px. Each email is rendered
from fixtures holding the reporter's cases (3 long Tonight tips, 4 Last night tiles, a
travel week of 5 sessions with "aerobic base", a Life context notice, Open this week
with one session) and measured: no word broken across lines, nothing spilling out of
its box, the boxes sharing a row one height, the phone layout where it should be.

Needs Playwright's Chromium: ``uv run playwright install --only-shell chromium`` once.
Playwright itself is a dev dependency; CI installs the browser and runs this module.

Set ``MYCOACH_EMAIL_SHOTS=<dir>`` to also save a screenshot of each email, light and
dark, at both widths.
"""

import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from mycoach.coaching.life_context import Episode, LifeContext
from mycoach.coaching.sleep_regularity import summarize_sleep_regularity
from mycoach.email import sender
from mycoach.models.life_context import EpisodeKind, Equipment, IllnessSeverity
from tests.test_email.test_body_block import _body, _briefing_html, _m
from tests.test_email.test_briefing_notes import NOTES as BRIEFING_NOTES
from tests.test_email.test_layout import EMAILS, _settings

sync_api = pytest.importorskip("playwright.sync_api")

PHONE, DESKTOP = 344, 600

LONG_TIPS = [
    {"tone": "neutral", "text": "No caffeine after 14:00 so tomorrow's swim starts rested"},
    {"tone": "watch", "text": "Lights out by 22:30 tomorrow, the alarm stays at 06:15"},
    {"tone": "good", "text": "Magnesium and a light dinner before bed"},
]

OPEN_ONE = {
    "sessions": [
        {
            "id": 11,
            "day": "Monday",
            "day_of_week": 0,
            "status": "overdue",
            "sport": "gym",
            "track": "gym",
            "title": "Squat Day",
            "intent": "strength",
            "duration_minutes": 75,
            "details": None,
            "notes": None,
        }
    ],
    "days_remaining": 2,
}


def _briefing(s: Any) -> None:
    sender.send_daily_briefing(
        BRIEFING_NOTES | {"tonight": LONG_TIPS},
        s,
        hrv={
            "hrv_7day_avg": 52,
            "hrv_last_night_ms": 48,
            "sleep_score": 84,
            "sleep_duration_minutes": 470,
            "sleep_deep_minutes": 90,
            "sleep_rem_minutes": 110,
            "sleep_light_minutes": 260,
            "sleep_awake_minutes": 10,
            "resting_hr": 52,
        },
        life=LifeContext(
            today=date(2026, 11, 19),
            episodes=[
                Episode(
                    id=1,
                    kind=EpisodeKind.ILLNESS,
                    started_on=date(2026, 11, 19),
                    ended_on=None,
                    severity=IllnessSeverity.MILD,
                )
            ],
            ramp_back=None,
        ),
        open_this_week=OPEN_ONE,
        # The 4th Last night tile: Wake time.
        sleep_regularity=summarize_sleep_regularity(
            [
                {"date": f"2026-11-{12 + i}", "bed_time": None, "wake_time": wake}
                for i, wake in enumerate(
                    ["06:10", "06:40", "06:05", "07:10", "06:20", "06:50", "06:15"]
                )
            ]
        ),
    )


def _session(day: str, sport: str, minutes: int, intent: str, title: str) -> dict[str, Any]:
    return {
        "day_name": day,
        "title": title,
        "sport": sport,
        "duration_minutes": minutes,
        "intent": intent,
        "notes": None,
        "details": None,
    }


def _travel_week(s: Any) -> None:
    sender.send_weekly_plan(
        "Build aerobic base",
        [
            _session("Monday", "gym", 50, "strength", "Upper body"),
            _session("Tuesday", "swimming", 45, "aerobic_base", "Easy swim"),
            _session("Wednesday", "running", 40, "aerobic_base", "Hotel treadmill"),
            _session("Thursday", "swimming", 50, "threshold", "Threshold swim"),
            _session("Saturday", "padel", 90, "skill", "Padel"),
        ],
        "2026-11-16",
        availability_source="default",
        notes={
            "focus": "One quality day.",
            "guardrails": [{"when": "Legs heavy", "then": "Skip the strides"}],
            "goal_assessment": "On track.",
        },
        settings=s,
        life=LifeContext(
            today=date(2026, 11, 15),
            episodes=[
                Episode(
                    id=1,
                    kind=EpisodeKind.TRAVEL,
                    started_on=date(2026, 11, 18),
                    ended_on=date(2026, 11, 20),
                    equipment=Equipment.HOTEL_GYM,
                    tz_shift_hours=6,
                )
            ],
            ramp_back=None,
        ),
    )


FIXTURES: dict[str, Callable[[Any], None]] = {
    "daily_briefing": _briefing,
    "post_workout": EMAILS["post_workout"],
    "weekly_plan": _travel_week,
    "weekly_recap": EMAILS["weekly_recap"],
}


def _render(name: str) -> str:
    with patch("mycoach.email.sender.send_email", return_value=True) as mock_send:
        FIXTURES[name](_settings())
    return str(mock_send.call_args[0][2])


class _Page:
    """A rendered email, measured on the browser's thread."""

    def __init__(self, browser: "_Browser", page: Any) -> None:
        self._browser, self._page = browser, page

    def evaluate(self, script: str, arg: Any = None) -> Any:
        return self._browser.run(lambda: self._page.evaluate(script, arg))


class _Browser:
    """Chromium on a thread of its own: Playwright's sync API runs an event loop, and the
    tests' async fixtures (pytest-asyncio) need theirs on the main thread."""

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._playwright = self.run(lambda: sync_api.sync_playwright().start())
        self._chromium = self.run(lambda: self._playwright.chromium.launch())

    def run(self, call: Callable[[], Any]) -> Any:
        return self._pool.submit(call).result()

    def page(self, html: str, width: int, scheme: str, shot: str | None) -> _Page:
        def open_page() -> Any:
            page = self._chromium.new_page(
                viewport={"width": width, "height": 800}, color_scheme=scheme
            )
            # The web fonts are not fetched: the fallbacks are as wide or wider.
            page.route("**/fonts.googleapis.com/**", lambda route: route.abort())
            page.set_content(html)
            if shot:
                page.screenshot(path=shot, full_page=True)
            return page

        return _Page(self, self.run(open_page))

    def close(self) -> None:
        self.run(self._chromium.close)
        self.run(self._playwright.stop)
        self._pool.shutdown()


@pytest.fixture(scope="module")
def browser() -> Iterator[_Browser]:
    try:
        b = _Browser()
    except Exception as e:  # noqa: BLE001 — no browser downloaded
        pytest.skip(f"no Chromium for Playwright: {e}")
    yield b
    b.close()


def _page(browser: _Browser, name: str, width: int, scheme: str = "light") -> _Page:
    shots = os.environ.get("MYCOACH_EMAIL_SHOTS")
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True)
    shot = f"{shots}/{name}-{width}-{scheme}.png" if shots else None
    return browser.page(_render(name), width, scheme, shot)


# Every visible text node's words, each word's line boxes: a word on 2+ lines is broken.
# A break after a hyphen ("early-/November") is a line break, not a broken word.
BROKEN_WORDS = """() => {
  const broken = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    if (!n.parentElement.offsetParent && n.parentElement.tagName !== 'BODY') continue;
    const re = /[^\\s-]+-?/g;
    let m;
    while ((m = re.exec(n.data))) {
      const r = document.createRange();
      r.setStart(n, m.index);
      r.setEnd(n, m.index + m[0].length);
      const rects = [...r.getClientRects()].filter(x => x.width);
      const tops = new Set(rects.map(x => Math.round(x.top)));
      if (tops.size > 1) broken.push(m[0]);
    }
  }
  return broken;
}"""

# Every visible element whose content is wider than its box, or that ends past the page.
OVERFLOWS = """() => {
  const out = [];
  for (const el of document.body.querySelectorAll('*')) {
    if (!el.offsetParent) continue;
    const r = el.getBoundingClientRect();
    if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflow === 'visible'
        && el.clientWidth) out.push(el.className || el.tagName);
    if (r.right > document.documentElement.clientWidth + 1)
      out.push('page:' + (el.className || el.tagName));
  }
  return out;
}"""

# Each visible table of boxes (stat grid, tips, week strip): its boxes grouped by the
# line they sit on (a phone stacks the tips), each box's [height, left, width].
ROWS = """(sel) => [...document.querySelectorAll(sel)].filter(t => t.offsetParent).map(t => {
  const lines = new Map();
  for (const tr of t.querySelectorAll(':scope > tbody > tr'))
    for (const td of tr.children) {
      if (/grid-(gap|vgap)|ws-gap|tip-gap/.test(td.className)) continue;
      const r = td.getBoundingClientRect();
      const top = Math.round(r.top);
      if (!lines.has(top)) lines.set(top, []);
      lines.get(top).push([r.height, r.left, r.width]);
    }
  return [...lines.values()];
})"""


@pytest.mark.parametrize("name", sorted(FIXTURES))
@pytest.mark.parametrize("width", [PHONE, DESKTOP])
def test_no_word_breaks_and_nothing_spills(browser: _Browser, name: str, width: int) -> None:
    page = _page(browser, name, width)
    assert page.evaluate(BROKEN_WORDS) == []
    assert page.evaluate(OVERFLOWS) == []
    _page(browser, name, width, "dark")


@pytest.mark.parametrize("name", sorted(FIXTURES))
@pytest.mark.parametrize("width", [PHONE, DESKTOP])
def test_boxes_sharing_a_row_are_one_height(browser: _Browser, name: str, width: int) -> None:
    page = _page(browser, name, width)
    for table in page.evaluate(ROWS, ".stat-grid, .stat-grid-phone, .tonight, .ws-strip"):
        for row in table:
            heights = [h for h, _, _ in row]
            assert max(heights) - min(heights) <= 1, (name, width, row)


@pytest.mark.parametrize("name", ["daily_briefing", "post_workout"])
def test_stat_tiles_sit_two_to_a_row_on_a_phone_and_three_at_600(
    browser: _Browser, name: str
) -> None:
    for width, per_row in ((PHONE, 2), (DESKTOP, 3)):
        (grid,) = _page(browser, name, width).evaluate(ROWS, ".stat-grid, .stat-grid-phone")
        assert {len(row) for row in grid} == {per_row}, (width, grid)


def test_tonight_tips_and_notices_stack_full_width_on_a_phone(browser: _Browser) -> None:
    page = _page(browser, "daily_briefing", PHONE)
    tips = page.evaluate(
        "() => [...document.querySelectorAll('.tip')].map(t => t.getBoundingClientRect())"
        ".map(r => [r.left, r.width, r.top])"
    )
    assert len(tips) == 3
    assert len({round(left) for left, _, _ in tips}) == 1, "one per row"
    assert all(abs(w - tips[0][1]) <= 1 and w > 290 for _, w, _ in tips), "full width"
    plan = _page(browser, "weekly_plan", PHONE)
    labels = plan.evaluate(
        "() => [...document.querySelectorAll('.notice-label')].filter(e => e.offsetParent)"
        ".map(l => [l.getBoundingClientRect().bottom,"
        " l.nextElementSibling.getBoundingClientRect().top])"
    )
    assert labels, "the travel week has a Life context notice"
    for label_bottom, text_top in labels:
        assert label_bottom <= text_top + 1, "the label sits above its text"


def test_the_week_strip_is_seven_days_at_600_and_a_day_list_on_a_phone(browser: _Browser) -> None:
    (strip,) = _page(browser, "weekly_plan", DESKTOP).evaluate(ROWS, ".ws-strip")
    assert [len(row) for row in strip] == [7]
    phone = _page(browser, "weekly_plan", PHONE)
    assert phone.evaluate(ROWS, ".ws-strip") == []
    lines = phone.evaluate(
        "() => [...document.querySelectorAll('.ws-list tr')].map(tr => tr.innerText)"
    )
    assert len(lines) == 7
    assert lines[1].split() == ["TUE", "SWIM", "45′", "·", "aerobic", "base"]
    assert sum("Travel" in line for line in lines) == 3


@pytest.mark.parametrize("name", ["daily_briefing", "post_workout"])
def test_a_section_heading_is_on_one_line_with_its_aside_below(
    browser: _Browser, name: str
) -> None:
    """Open this week's "1 left · 2 days remaining", the briefing's "from your open
    sessions"."""
    page = _page(browser, name, PHONE)
    pairs = page.evaluate(
        "() => [...document.querySelectorAll('.hd-aside')].filter(e => e.offsetParent)"
        ".map(a => [a.previousElementSibling, a].map(e => {"
        " const r = e.getBoundingClientRect(); return [r.top, r.bottom, r.height]; }))"
    )
    assert pairs
    for head, aside in pairs:
        assert head[2] < 24, "the heading is on one line"
        assert aside[0] >= head[1] - 1, "the aside is on its own line below"


@pytest.mark.parametrize(
    ("readings", "value", "rest"),
    [
        ([_m(d, weight=80.0 + 0.1 * d) for d in range(28)], "80.8 kg", "−0.70 kg/wk"),
        ([_m(0, waist=89.5), _m(28, waist=92.0)], "−2.5 cm", "in 4 weeks"),
    ],
    ids=["weight trend", "waist change"],
)
def test_a_long_body_value_wraps_under_itself_on_a_phone(
    browser: _Browser, readings: list[dict[str, Any]], value: str, rest: str
) -> None:
    """The rate goes under the weight, each part whole (#312); one line at 600 px."""
    html = _briefing_html(_body(readings))
    phone = browser.page(html, PHONE, "light", None)
    assert phone.evaluate(OVERFLOWS) == []
    long_value = (
        "() => [...document.querySelectorAll('.mval')].map(e => e.innerText)"
        f".find(t => t.includes('{rest}'))"
    )
    assert phone.evaluate(long_value).split("\n") == [value, rest]
    desktop = browser.page(html, DESKTOP, "light", None).evaluate(long_value)
    assert desktop.replace(" · ", " ") == f"{value} {rest}"
