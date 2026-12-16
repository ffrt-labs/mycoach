"""The shared email layout system (#231): width, spacing, dividers, dark mode.

Every email is rendered through its public ``send_*`` function with today's
(v4) content, and the HTML handed to ``send_email`` is inspected.
"""

import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from mycoach.coaching.life_context import Episode, LifeContext, RampBack
from mycoach.config import Settings
from mycoach.email import sender
from mycoach.email.design_tokens import BAR_STYLES, BORDER_STYLES, CHIP_STYLES, TEXT_STYLES
from mycoach.email.recap_views import LoadBar, load_rows
from mycoach.models.life_context import EpisodeKind, Equipment, IllnessSeverity
from tests.test_coaching.prompt_cases import WEEK_2026_11_02_ADHERENCE
from tests.test_email.test_briefing_notes import NOTES as BRIEFING_NOTES
from tests.test_email.test_post_workout_notes import NOTES as POST_WORKOUT_NOTES
from tests.test_email.test_post_workout_stats import LAST_SWIM, ZONED_SWIM
from tests.test_email.test_recap_notes import GYM_SETS, HEALTH_WEEK, _load_focus
from tests.test_email.test_recap_notes import NOTES as RECAP_NOTES

# The stat grid, zone bar and trend's numbers (#239), on the fixture's own activity.
SWIM_NUMBERS = {k: v for k, v in ZONED_SWIM.items() if k not in ("external_id", "title")}


def _settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        email_enabled=True,
        email_from="coach@example.com",
        email_to="user@example.com",
        email_resend_api_key="re_test_key",
        email_smtp_host="",
        env="test",
    )


def _daily_briefing(s: Settings) -> None:
    sender.send_daily_briefing(
        # Three tips, the most there can be: thirds of the row are the uneven case.
        BRIEFING_NOTES
        | {"tonight": [*BRIEFING_NOTES["tonight"], {"tone": "good", "text": "Magnesium"}]},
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
        open_this_week={
            "sessions": [
                {
                    "id": 11,  # the open session BRIEFING_NOTES recommends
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
            "days_remaining": 4,
        },
    )


def _post_workout(s: Settings) -> None:
    sender.send_post_workout(
        POST_WORKOUT_NOTES,
        "Morning Swim",
        s,
        activity={"external_id": "g-walk-1107", "title": "Morning Swim", **SWIM_NUMBERS},
        history=[LAST_SWIM],
        week=WEEK_2026_11_02_ADHERENCE,  # type: ignore[arg-type]
        life=LifeContext(
            today=date(2026, 11, 19),
            episodes=[],
            ramp_back=RampBack(
                episode_id=1, day=2, length=5, load_pct=60, ends_on=date(2026, 11, 22)
            ),
        ),
        open_this_week={
            "sessions": [
                {
                    "id": 1,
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
            "days_remaining": 4,
        },
    )


def _weekly_plan(s: Settings) -> None:
    sender.send_weekly_plan(
        "Build aerobic base",
        [
            {
                "day_name": "Monday",
                "title": "Squat Day",
                "sport": "gym",
                "duration_minutes": 75,
                "intent": "strength",
                "notes": "Heavy",
                "details": {
                    "exercises": [
                        {"name": "Squat", "sets": 4, "reps": 5},
                        {"name": "Deadlift", "sets": 36, "reps": 5},
                    ]
                },
            },
            {
                "day_name": "Tuesday",
                "title": "Easy swim",
                "sport": "swimming",
                "duration_minutes": 45,
                "intent": "threshold",
                "notes": "The only hard session.",
                "details": {
                    "blocks": [
                        {
                            "phase": "main",
                            "set": "8×100",
                            "cue": None,
                            "target": "RPE 6",
                            "rest_s": 20,
                        }
                    ],
                    "foot": "Total ~2000 m.",
                },
            },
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


def _weekly_recap(s: Settings) -> None:
    sender.send_weekly_recap(
        RECAP_NOTES | {"block_suggestion": "Start a 4-week strength block."},
        "2026-11-09",
        s,
        adherence=WEEK_2026_11_02_ADHERENCE,
        episodes=[],
        health_week=[
            *HEALTH_WEEK,
            {
                "snapshot_date": "2026-11-08",
                "load_focus": _load_focus(aerobic_low_target_min=300, aerobic_low_target_max=600),
            },
        ],
        gym_sets=GYM_SETS,
        has_mesocycle=False,
        plan_failed=True,
    )


def _weekly_recap_nothing_logged(s: Settings) -> None:
    """The 05 artboard: nothing done, no health data, the cause quick replies (#237)."""
    sessions = [
        dict(
            row,
            completed=False,
            status="not_done",
            on_planned_day=None,
            actual_day=None,
            substitute=None,
        )
        for row in WEEK_2026_11_02_ADHERENCE["sessions"]
    ]
    sender.send_weekly_recap(
        {"week_summary": "No activity, gym log or health data this week."},
        "2026-11-02",
        s,
        adherence=WEEK_2026_11_02_ADHERENCE
        | {"completed_sessions": 0, "substituted_sessions": 0, "sessions": sessions},
        episodes=[],
        today=date(2026, 11, 9),
        health_days_missing=7,
        garmin_auth_failed=True,
    )


def _weekly_recap_quick_replies(s: Settings) -> None:
    """The 05 artboard: a quiet week with Coach notes, so both the cause quick replies
    and Next week follow the hero."""
    sessions = [
        dict(row, completed=False, status="not_done", on_planned_day=None, actual_day=None)
        for row in WEEK_2026_11_02_ADHERENCE["sessions"]
    ]
    sender.send_weekly_recap(
        RECAP_NOTES,
        "2026-11-02",
        s,
        adherence=WEEK_2026_11_02_ADHERENCE
        | {"completed_sessions": 0, "substituted_sessions": 0, "sessions": sessions},
        episodes=[],
        today=date(2026, 11, 9),
        health_days_missing=7,
    )


def _no_availability(s: Settings) -> None:
    sender.send_no_availability("2026-11-23", s)


def _garmin_auth_failed(s: Settings) -> None:
    sender.send_garmin_auth_failed("rate limited", s)


def _briefing_unavailable(s: Settings) -> None:
    sender.send_briefing_unavailable(
        "Thu 19 Nov",
        failures=1,
        is_broken=False,
        can_still_retry=True,
        detail="No sleep data",
        last_upload=datetime(2026, 11, 18, 5, 20, tzinfo=UTC),
        device_name="Forerunner 965",
        settings=s,
    )


EMAILS: dict[str, Callable[[Settings], None]] = {
    "daily_briefing": _daily_briefing,
    "post_workout": _post_workout,
    "weekly_plan": _weekly_plan,
    "weekly_recap": _weekly_recap,
    "weekly_recap_nothing_logged": _weekly_recap_nothing_logged,
    "weekly_recap_quick_replies": _weekly_recap_quick_replies,
    "no_availability": _no_availability,
    "garmin_auth_failed": _garmin_auth_failed,
    "briefing_unavailable": _briefing_unavailable,
}


def _render(name: str) -> str:
    with patch("mycoach.email.sender.send_email", return_value=True) as mock_send:
        EMAILS[name](_settings())
    return str(mock_send.call_args[0][2])


@pytest.fixture(params=sorted(EMAILS))
def html(request: pytest.FixtureRequest) -> str:
    return _render(request.param)


def test_every_email_is_a_600px_table_and_no_420_remains(html: str) -> None:
    assert re.search(r'<table[^>]*class="email"[^>]*width="600"', html)
    assert "max-width:600px" in html
    assert "420" not in html


def _tds(html: str, cls: str) -> list[dict[str, str]]:
    """Every ``<td>`` carrying class ``cls``, as {property: value} of its inline style."""
    cells = []
    for tag in re.findall(r"<td\b[^>]*>", html):
        classes = re.search(r'class="([^"]*)"', tag)
        if not classes or cls not in classes.group(1).split():
            continue
        style = re.search(r'style="([^"]*)"', tag)
        cells.append(_style(style.group(1) if style else ""))
    return cells


def _style(decls: str) -> dict[str, str]:
    """An inline style's declarations as {property: value}."""
    return {
        k.strip(): v.strip()
        for k, _, v in (d.partition(":") for d in decls.split(";"))
        if k.strip()
    }


def _media_block(html: str, query: str) -> str:
    """The body of the first ``@media`` rule whose query contains ``query``."""
    start = re.search(r"@media[^{]*" + re.escape(query) + r"[^{]*\{", html)
    assert start, f"no @media rule for {query}"
    depth, i = 1, start.end()
    while depth:
        depth += {"{": 1, "}": -1}.get(html[i], 0)
        i += 1
    return html[start.end() : i - 1]


def test_side_padding_is_40px_inline(html: str) -> None:
    cells = _tds(html, "px")
    assert cells
    for style in cells:
        assert style.get("padding-left") == "40px", style
        assert style.get("padding-right") == "40px", style


DIVIDER = "1px solid #e7e5e4"


def _closes_layout(hero: dict[str, str]) -> bool:
    """A hero that holds all its own blocks (the weekly plan's strip and notices, 03
    artboard) ends 32 px down; the first section after it is a regular one."""
    return hero["padding-bottom"] == "32px"


def test_the_hero_opens_with_32px_and_the_first_section_after_it_sits_inside_it(
    html: str,
) -> None:
    """In the artboards the block after the hero (Do today, Next week, the stat grid)
    belongs to the hero: 0 / 32 px and no divider above it."""
    (hero,) = _tds(html, "hero")
    assert hero["padding-top"] == "32px"
    sections = _tds(html, "section")
    if sections and not _closes_layout(hero):
        assert sections[0] in _tds(html, "hero-block"), sections[0]


def test_a_hero_block_hugs_the_hero_with_no_divider(html: str) -> None:
    for style in _tds(html, "hero-block"):
        assert (style["padding-top"], style["padding-bottom"]) == ("0px", "32px"), style
        assert "border-top" not in style, style


def test_a_hero_block_draws_no_divider_from_a_class_either(html: str) -> None:
    """``block-b`` gives a cell a top border from base.html, so a hero block must not
    carry it, or the divider comes back in every client that keeps <style>."""
    for tag in re.findall(r"<td\b[^>]*\bhero-block\b[^>]*>", html):
        assert "block-b" not in tag, tag


def test_every_other_section_has_32_32_padding_under_a_divider(html: str) -> None:
    in_hero = _tds(html, "hero-block")
    for style in _tds(html, "section"):
        if style in in_hero:
            continue
        assert (style["padding-top"], style["padding-bottom"]) == ("32px", "32px"), style
        assert style.get("border-top") == DIVIDER, style


def test_the_recap_quick_replies_and_next_week_both_sit_in_the_hero() -> None:
    """The 05 artboard: the cause quick replies, then Next week, both 0 / 32 px under
    the hero with no divider; Sessions is the first regular section."""
    html = _render("weekly_recap_quick_replies")
    assert html.index("I was ill") < html.index("Next week") < html.index("Sessions")
    sections = _tds(html, "section")
    assert len(_tds(html, "hero-block")) == 2
    assert sections[:2] == _tds(html, "hero-block")
    assert (sections[2]["padding-top"], sections[2].get("border-top")) == ("32px", DIVIDER)


def test_the_weekly_plan_rules_sit_under_a_divider_with_32px_above() -> None:
    """The 03 artboard: "Rules this week" is a regular section, its label off the line."""
    html = _render("weekly_plan")
    (hero,) = _tds(html, "hero")
    assert hero["padding-bottom"] == "32px"
    rules = _tds(html, "section")[0]
    assert (rules["padding-top"], rules["padding-bottom"]) == ("32px", "32px")
    assert rules.get("border-top") == DIVIDER


def test_the_weekly_plan_default_schedule_notice_sits_in_the_hero() -> None:
    html = _render("weekly_plan")
    # The hero holds nested tables (the week strip), so locate by position, not by </td>.
    hero_start = html.index('class="px hero"')
    starts = [m.start() for m in re.finditer(r'class="px section', html)]
    assert hero_start < html.index("Planned against your standing schedule") < starts[0]
    assert starts[0] < html.index("Rules this week") < starts[1], "Guardrails come first (#243)"
    assert starts[1] < html.index("Squat Day") < starts[2], "then Monday's card"


def test_an_included_block_right_after_the_hero_is_the_first_section() -> None:
    """Without Coach notes, the code-rendered Last night block is what follows the hero."""
    with patch("mycoach.email.sender.send_email", return_value=True) as mock_send:
        sender.send_daily_briefing(None, _settings(), hrv={"hrv_7day_avg": 52})
    html = str(mock_send.call_args[0][2])
    sections = _tds(html, "section")
    assert sections[0]["padding-top"] == "0px"
    assert html.index("HRV") > html.index('class="px section')


@pytest.mark.parametrize("name", ["daily_briefing", "post_workout", "weekly_recap"])
def test_todays_content_is_laid_out_in_sections(name: str) -> None:
    """The fixtures fill every field, so each coaching email has several sections."""
    assert len(_tds(_render(name), "section")) >= 4


def test_the_cta_is_full_width_with_a_10px_radius(html: str) -> None:
    (cta,) = re.findall(r'<a [^>]*class="cta"[^>]*>', html)
    assert "display:block" in cta
    assert "border-radius:10px" in cta
    assert "padding:15px 0" in cta


def test_dark_mode_overrides_every_tone_and_chip(html: str) -> None:
    from mycoach.email.design_tokens import CHIP_STYLES

    dark = _media_block(html, "prefers-color-scheme: dark")
    for name, style in CHIP_STYLES.items():
        rule = re.search(r"\.c-" + re.escape(name) + r"\s*\{([^}]*)\}", dark)
        assert rule, name
        assert f"background:{style.dark.bg} !important" in rule.group(1)
        assert f"color:{style.dark.fg} !important" in rule.group(1)


def test_every_badge_is_a_chip_coloured_from_the_shared_styles(html: str) -> None:
    from mycoach.email.design_tokens import CHIP_STYLES

    classes = [c for attr in re.findall(r'class="([^"]*)"', html) for c in attr.split()]
    assert not [c for c in classes if c == "badge" or c.startswith("b-")]
    assert re.search(r"\.b-\w+\s*\{", html) is None, "no hand-typed badge colours"
    for c in classes:
        if c.startswith("c-"):
            assert c[2:] in CHIP_STYLES, c


def test_the_weekly_plan_sport_chips_keep_their_colours() -> None:
    html = _render("weekly_plan")
    assert '<span class="chip c-warm">gym</span>' in html
    assert '<span class="chip c-info">swimming</span>' in html


def test_side_padding_drops_to_20px_at_480px_and_below(html: str) -> None:
    rule = re.search(r"\.px\s*\{([^}]*)\}", _media_block(html, "max-width:480px"))
    assert rule
    assert re.search(r"padding-left:\s*20px\s*!important", rule.group(1))
    assert re.search(r"padding-right:\s*20px\s*!important", rule.group(1))


def test_the_weekly_plan_eyebrow_dates_the_week_like_the_artboard() -> None:
    html = _render("weekly_plan")
    assert '<div class="sec" style="margin-bottom:12px;">Week of 16 Nov</div>' in html
    assert "2026-11-16" not in html


def test_the_week_strip_day_cells_share_one_width_and_one_height() -> None:
    """Seven same-styled boxes in one table row: a row's cells share its height, and the
    fixed layout splits the width left by the gaps equally among them (03 artboard)."""
    html = _render("weekly_plan")
    start = html.rindex("<td", 0, html.index('class="ws-day'))
    strip = html[start : html.index("</table>", start)]
    cells = _tds(strip, "ws-day")
    assert len(cells) == 7
    # The box (border, radius, padding) is the row cell itself, not a table nested in it.
    assert "<table" not in strip
    for style in cells:
        assert style["border-radius"] == "8px"
        assert "width" not in style
    # Every day cell has the same box; the 4 px gaps are spacer cells between them.
    boxes = [{k: v for k, v in s.items() if k != "border"} for s in cells]
    assert all(b == boxes[0] for b in boxes), boxes
    assert len(re.findall(r'<td class="ws-gap"[^>]*width="4"', strip)) == 6


# --- Boxes in a row (#248, #276): each box is a row cell, so a row's boxes share one
# height; 8px spacer cells between them, so the row is flush with the content edge -----


def _box_table(html: str, cls: str) -> tuple[str, list[list[tuple[set[str], dict[str, str]]]]]:
    """The first table of class ``cls``: its opening tag, and each row's cells as
    (classes, inline style)."""
    start = html.index(f'class="{cls}')
    tag = html[html.rindex("<table", 0, start) : html.index(">", start) + 1]
    body = html[start : html.index("</table>", start)]
    rows = []
    for row in body.split("<tr")[1:]:
        cells = []
        for td in re.findall(r"<td\b[^>]*>", row):
            classes = re.search(r'class="([^"]*)"', td)
            style = re.search(r'style="([^"]*)"', td)
            cells.append(
                (
                    set(classes.group(1).split()) if classes else set(),
                    _style(style.group(1)) if style else {},
                )
            )
        rows.append(cells)
    return tag, rows


def _assert_boxes_in_rows(html: str, cls: str, box: str, per_row: int) -> None:
    """``per_row`` boxes (cells of class ``box``, or an empty filler) to a row, an 8px
    spacer cell between them, and an 8px spacer row between rows."""
    table, rows = _box_table(html, cls)
    assert "table-layout:fixed" in table, "content must not widen a column"
    # Separate borders, or the cells' rounded corners are ignored; no spacing, which
    # would inset the boxes from the content edge.
    assert "border-collapse:separate;border-spacing:0;" in table
    box_rows = [r for r in rows if not any("grid-vgap" in c for c, _ in r)]
    gaps = [r for r in rows if any("grid-vgap" in c for c, _ in r)]
    assert box_rows
    assert len(gaps) == len(box_rows) - 1
    for cells in gaps:
        assert {s["height"] for c, s in cells if "grid-vgap" in c} == {"8px"}
    for cells in box_rows:
        boxes = [(c, s) for c, s in cells if "grid-gap" not in c]
        spacers = [s for c, s in cells if "grid-gap" in c]
        assert len(boxes) == per_row
        assert [s["width"] for s in spacers] == ["8px"] * (per_row - 1)
        assert cells[0] == boxes[0] and cells[-1] == boxes[-1], "flush with the edge"
        for classes, style in boxes:
            assert "width" not in style, "the fixed layout shares the width equally"
            if box in classes:
                assert style["border-radius"] == "10px", "the cell is the box"


@pytest.mark.parametrize("name", ["post_workout", "daily_briefing"])
def test_stat_tiles_sit_three_to_a_row_in_equal_height_boxes(name: str) -> None:
    _assert_boxes_in_rows(_render(name), "stat-grid", "tile", 3)


@pytest.mark.parametrize("name", ["post_workout", "daily_briefing"])
def test_stat_tiles_sit_two_to_a_row_on_phones(name: str) -> None:
    html = _render(name)
    _assert_boxes_in_rows(html, "stat-grid-phone", "tile", 2)
    phone, _ = _box_table(html, "stat-grid-phone")
    # Hidden unless the phone media query shows it: clients without media queries
    # keep the 600 px grid (the accepted limitation).
    assert "display:none" in phone and "mso-hide:all" in phone
    narrow = _media_block(html, "max-width:480px")
    assert re.search(r"\.stat-grid\s*\{[^}]*display:none !important", narrow)
    assert re.search(r"\.stat-grid-phone\s*\{[^}]*display:table !important", narrow)


def test_the_tonight_tips_sit_in_one_row_of_equal_height_boxes() -> None:
    _assert_boxes_in_rows(_render("daily_briefing"), "tonight", "tip", 3)


def test_the_tonight_tips_and_notices_stack_full_width_on_phones() -> None:
    narrow = _media_block(_render("daily_briefing"), "max-width:480px")
    for cls in ("tip", "notice-label", "notice-text"):
        rule = re.search(r"\." + cls + r"[^{]*\{([^}]*)\}", narrow)
        assert rule, cls
        assert "display:block !important" in rule.group(1), cls
        assert "width:auto !important" in rule.group(1), cls
    gap = re.search(r"\.tip-gap[^{]*\{([^}]*)\}", narrow)
    assert gap and "height:8px !important" in gap.group(1), "8px between stacked tips"


def test_the_notice_label_sits_above_its_text_on_phones() -> None:
    html = _render("weekly_plan")
    assert 'class="notice-label"' in html and 'class="notice-text"' in html
    rule = re.search(r"\.notice-label[^{]*\{([^}]*)\}", _media_block(html, "max-width:480px"))
    assert rule and "padding:0 0 4px !important" in rule.group(1)


@pytest.mark.parametrize("name", ["daily_briefing", "post_workout"])
def test_a_section_headers_aside_drops_under_its_heading_on_phones(name: str) -> None:
    html = _render(name)
    assert 'class="sec hd-main"' in html and "hd-aside" in html
    rule = re.search(r"\.hd-aside[^{]*\{([^}]*)\}", _media_block(html, "max-width:480px"))
    assert rule and "display:block !important" in rule.group(1)
    assert "text-align:left !important" in rule.group(1)


def test_the_open_this_week_detail_line_is_in_the_text_font() -> None:
    html = _render("daily_briefing")
    detail = re.search(r'<div class="([^"]*)"[^>]*>[^<]*gym · strength', html)
    assert detail and "msub" not in detail.group(1).split()


def test_the_week_strip_is_a_list_of_days_on_phones() -> None:
    html = _render("weekly_plan")
    start = html.index('class="ws-list')
    tag = html[html.rindex("<table", 0, start) : html.index(">", start) + 1]
    assert "display:none" in tag and "mso-hide:all" in tag
    body = html[start : html.index("</table>", start)]
    assert re.findall(r'class="ws-list-day[^"]*"[^>]*>([A-Z]{3})<', body) == [
        "MON",
        "TUE",
        "WED",
        "THU",
        "FRI",
        "SAT",
        "SUN",
    ]
    assert "GYM 75′ · strength" in body and "SWIM 45′ · threshold" in body
    assert body.count(">Travel<") == 3
    narrow = _media_block(html, "max-width:480px")
    assert re.search(r"\.ws-strip\s*\{[^}]*display:none !important", narrow)
    assert re.search(r"\.ws-list\s*\{[^}]*display:table !important", narrow)


# --- No page background (#276): every client shows its own --------------------------


def test_the_email_sets_no_page_background_in_either_mode(html: str) -> None:
    sheet = html[html.index("<style>") : html.index("</style>")]
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", sheet):
        names = {n.strip() for n in selectors.split(",")}
        if names & {"body", ".wrap", ".email"}:
            assert "background" not in body, (selectors, body)
    body = html[html.index("<body") :]
    for tag in re.findall(r"<(?:body|div|table)\b[^>]*>", body):
        if re.search(r'class="(wrap|email)"', tag):
            assert "background" not in tag, tag


def test_a_box_that_is_white_in_light_mode_is_transparent_in_dark_mode(html: str) -> None:
    dark = _media_block(html, "prefers-color-scheme: dark")
    option = re.search(r"\.option\s*\{([^}]*)\}", dark)
    assert option and "background:transparent !important" in option.group(1)
    for name, style in CHIP_STYLES.items():
        if style.light.bg == "#ffffff":
            assert style.dark.bg == "transparent", name


def test_the_recommended_chip_sits_8px_after_the_option_title() -> None:
    html = _render("daily_briefing")
    chip = re.search(r'<span style="([^"]*)"><span class="chip [^"]*">Recommended<', html)
    assert chip, "the chip is wrapped"
    assert "margin-left:8px" in chip.group(1)
    assert html[: chip.start()].endswith("</span>"), "no stray space before it"


@pytest.mark.parametrize("name", ["post_workout", "daily_briefing"])
def test_a_stat_value_and_its_unit_never_wrap(name: str) -> None:
    values = re.findall(r'<div class="strong tile-v" style="([^"]*)">', _render(name))
    assert values
    for decls in values:
        assert _style(decls).get("white-space") == "nowrap", decls


@pytest.mark.parametrize("name", ["post_workout", "weekly_recap"])  # the briefing has none
def test_the_action_numbers_are_centred_in_their_circles(name: str) -> None:
    markers = re.findall(r'<span\b[^>]*style="([^"]*)">(\d)</span>', _render(name))
    assert [n for _, n in markers][:2] == ["1", "2"]
    for decls, _ in markers:
        style = _style(decls)
        # The line box fills the circle: no font shorthand resetting it to "normal" after.
        order = [k for k in style if k in ("line-height", "font")]
        assert order[-1] == "line-height" or "/" + style["height"] in style["font"], decls
        assert style.get("line-height", style["height"]) == style["height"], decls


# --- Borders and badges in dark mode (#252) -------------------------------------------


def test_dark_mode_overrides_every_border_class(html: str) -> None:
    dark = _media_block(html, "prefers-color-scheme: dark")
    for name, style in BORDER_STYLES.items():
        rule = re.search(r"\.bd-" + re.escape(name) + r"\s*\{([^}]*)\}", dark)
        assert rule, name
        assert f"border-color:{style.dark} !important" in rule.group(1), name


def _dark_border_classes(dark: str) -> set[str]:
    """Every class the dark-mode block gives an ``!important`` border colour."""
    classes: set[str] = set()
    for selectors, body in re.findall(r"([^{}]+)\{([^}]*)\}", dark):
        if re.search(r"border-color:[^;]*!important", body):
            classes |= set(re.findall(r"\.([\w-]+)", selectors))
    return classes


def test_every_inline_border_colour_has_a_dark_mode_override(html: str) -> None:
    """An inline border colour beats the style sheet unless dark mode overrides it with
    !important: without a class that does, the border stays light on a dark page."""
    overridden = _dark_border_classes(_media_block(html, "prefers-color-scheme: dark"))
    body = html[html.index("<body") :]
    bare = []
    for tag in re.findall(r"<\w+\b[^>]*>", body):
        style = re.search(r'style="([^"]*)"', tag)
        if not style:
            continue
        coloured = [
            f"{k}:{v}"
            for k, v in _style(style.group(1)).items()
            if k.startswith("border") and re.search(r"#[0-9a-fA-F]{3,6}", v)
        ]
        classes = re.search(r'class="([^"]*)"', tag)
        if coloured and not overridden & set(classes.group(1).split() if classes else []):
            bare.append((coloured, tag[:120]))
    assert not bare, bare


def _dark_background_classes(dark: str) -> set[str]:
    """Every class the dark-mode block gives an ``!important`` background."""
    classes: set[str] = set()
    for selectors, body in re.findall(r"([^{}]+)\{([^}]*)\}", dark):
        if re.search(r"background(?:-color)?:[^;]*!important", body):
            classes |= set(re.findall(r"\.([\w-]+)", selectors))
    return classes


def test_every_inline_background_colour_has_a_dark_mode_override(html: str) -> None:
    """An inline background beats the style sheet unless dark mode overrides it with
    !important: without a class that does, the box stays light on a dark page (#263)."""
    overridden = _dark_background_classes(_media_block(html, "prefers-color-scheme: dark"))
    body = html[html.index("<body") :]
    bare = []
    for tag in re.findall(r"<\w+\b[^>]*>", body):
        style = re.search(r'style="([^"]*)"', tag)
        if not style:
            continue
        coloured = [
            f"{k}:{v}"
            for k, v in _style(style.group(1)).items()
            if k in ("background", "background-color") and re.search(r"#[0-9a-fA-F]{3,6}", v)
        ]
        classes = re.search(r'class="([^"]*)"', tag)
        if coloured and not overridden & set(classes.group(1).split() if classes else []):
            bare.append((coloured, tag[:120]))
    assert not bare, bare


@pytest.mark.parametrize("name", ["post_workout", "weekly_recap"])  # the briefing has none
def test_the_action_numbers_take_the_accent_chip_colours(name: str) -> None:
    """The numbered circles in the "Next time" card take the accent chip's light colours
    inline and carry its class, which dark mode gives the accent dark colours."""
    accent = CHIP_STYLES["accent"]
    html = _render(name)
    rule = re.search(r"\.c-accent\s*\{([^}]*)\}", _media_block(html, "prefers-color-scheme: dark"))
    assert rule
    assert f"background:{accent.dark.bg} !important" in rule.group(1)
    assert f"color:{accent.dark.fg} !important" in rule.group(1)
    markers = re.findall(r"(<span\b[^>]*>)\d</span>", html)
    assert markers
    for tag in markers:
        classes = re.search(r'class="([^"]*)"', tag)
        assert classes and "c-accent" in classes.group(1).split(), tag
        style = _style(re.search(r'style="([^"]*)"', tag).group(1))  # type: ignore[union-attr]
        assert (style["background"], style["color"]) == (accent.light.bg, accent.light.fg), tag


def test_the_if_and_plus_one_badges_take_the_mark_chip_colours() -> None:
    """The IF and +1 badges are coloured by the shared "mark" chip style: its class
    carries the dark colours (legible, per test_tones), and the inline light colours
    are read from it, so light mode keeps its dark badge."""
    mark = CHIP_STYLES["mark"].light
    seen = set()
    for name in EMAILS:
        for tag, text in re.findall(r"(<span\b[^>]*>)(IF|\+1)</span>", _render(name)):
            seen.add(text)
            classes = re.search(r'class="([^"]*)"', tag)
            assert classes and "c-mark" in classes.group(1).split(), (name, tag)
            style = _style(re.search(r'style="([^"]*)"', tag).group(1))  # type: ignore[union-attr]
            assert (style["background"], style["color"]) == (mark.bg, mark.fg), (name, tag)
    assert seen == {"IF", "+1"}, "the fixtures render both badges"


TEMPLATES = sorted((Path(sender.__file__).parent / "templates").rglob("*.html"))


def test_no_template_types_a_border_colour() -> None:
    """BORDER_STYLES is the one source of border colours: no template (style sheet or
    inline style) types one, so a class and its inline twin cannot drift apart."""
    colours = {c for s in BORDER_STYLES.values() for c in (s.light, s.dark)}
    typed = [
        (path.name, decl)
        for path in TEMPLATES
        for decl in re.findall(r"border[\w-]*\s*:[^;}\"]*", path.read_text())
        if any(c in decl for c in colours)
    ]
    assert TEMPLATES
    assert not typed, typed


def test_the_gaps_between_sleep_stage_bands_show_the_clients_page() -> None:
    """The 2px gaps are border spacing, not a border painted in a page colour the email
    no longer has (#276)."""
    html = _render("daily_briefing")
    bands = re.findall(r'<td class="(sl-[\w-]+)" style="([^"]*)"', html)
    assert len(bands) == 3, bands
    for _, style in bands:
        assert "border" not in style, style
    table = html[html.rindex("<table", 0, html.index('class="sl-')) :]
    assert "border-collapse:separate;border-spacing:2px 0;" in table.split(">", 1)[0]


def test_tones_text_colours_are_inline_in_light_and_overridden_in_dark(html: str) -> None:
    """A TEXT_STYLES colour typed inline (the block table's phase, a routine-error set
    count) carries its ``tx-<name>`` class, which dark mode recolours."""
    dark = _media_block(html, "prefers-color-scheme: dark")
    body = html[html.index("<body") :]
    for name, shade in TEXT_STYLES.items():
        rule = re.search(r"\.tx-" + re.escape(name) + r"\s*\{([^}]*)\}", dark)
        assert rule and f"color:{shade.dark} !important" in rule.group(1), name
        for tag in re.findall(r"<\w+\b[^>]*>", body):
            style = re.search(r'style="([^"]*)"', tag)
            if style and _style(style.group(1)).get("color") == shade.light:
                classes = re.search(r'class="([^"]*)"', tag)
                assert classes and f"tx-{name}" in classes.group(1).split(), tag


@pytest.mark.parametrize(
    ("name", "pattern", "text"),
    [
        # The routine-error count ("3* × 5"), and each block's phase cell.
        ("weekly_plan", r"<td\b[^>]*>3\*[^<]*</td>", "warm"),
        ("post_workout", r'<td class="sec\b[^>]*width:96px[^>]*>', "body"),
    ],
)
def test_the_routine_error_count_and_block_phase_take_their_text_style(
    name: str, pattern: str, text: str
) -> None:
    """The routine-error set count stays warm and a block's phase stays body-coloured
    in dark mode, instead of the white or grey of the cell's own class."""
    tags = re.findall(pattern, _render(name))
    assert tags
    for tag in tags:
        assert f"tx-{text}" in re.search(r'class="([^"]*)"', tag).group(1).split(), tag  # type: ignore[union-attr]


def test_no_inline_style_types_a_tones_text_colour() -> None:
    colours = {s.light for s in TEXT_STYLES.values()}
    typed = [
        (path.name, style)
        for path in TEMPLATES
        for style in re.findall(r'style="([^"]*)"', path.read_text())
        if any(re.search(r"(?<![\w-])color:" + re.escape(c), style) for c in colours)
    ]
    assert not typed, typed


# --- The recap load bar (#253) ---------------------------------------------------------


def _load_bar(html: str) -> str:
    """The first ``load-bar`` table, nested tables and all."""
    start = html.index('<table class="load-bar"')
    depth, i = 0, start
    for tag in re.finditer(r"<(/?)table\b", html[start:]):
        depth += -1 if tag.group(1) else 1
        if not depth:
            i = start + tag.end()
            break
    return html[start : html.index(">", i) + 1]


def test_the_load_bar_is_one_bar_with_the_band_behind_the_value() -> None:
    """One bar: the target band is the background of its segments' cells, padded
    taller than the bar, and the bar is a nested cell in front: the value's fill
    where it reaches, the track after it. Nested tables and cell backgrounds only:
    no positioning, flexbox or grid."""
    html = _render("weekly_recap")
    bar = _load_bar(html)
    behind = re.findall(r'<td class="bar-seg( bar-band)?"', bar)
    front = re.findall(r'<td(?: class="bar-([\w-]+)")? style="height:6px;', bar)

    # 412 on a 300–600 target: track, band under the fill, band, track (see below).
    # The band shows through where neither fill nor track is drawn in front.
    assert [b.strip() or "-" for b in behind] == ["-", "bar-band", "bar-band", "-"]
    assert front == ["in-range", "in-range", "", "track"]
    band = _tds(bar, "bar-band")
    assert all(_style("padding:3px 0").items() <= s.items() for s in band), band
    assert not re.search(r"position|display:\s*(flex|grid)", bar)
    assert html[html.index(bar) + len(bar) :].lstrip().startswith("</td>"), "no second bar"


def test_a_load_rows_rule_sits_under_its_bar() -> None:
    """The rule between load rows closes a row with a bar below the bar, not between
    the label and the bar it belongs to; a row without a bar keeps it under the value."""
    html = _render("weekly_recap")
    rows = re.findall(r'<tr class="load-row load-row-(\w+)">(.*?)</tr>', html, re.S)
    ruled = {key: "mrow" in cells for key, cells in rows}
    assert ruled == {"aerobic_low": False, "aerobic_high": True, "anaerobic": True}
    start = html.index('<table class="load-bar"')
    assert "mrow" in html[html.rindex("<td", 0, start) : start]


def test_the_load_bar_colours_come_from_bar_styles_light_and_dark() -> None:
    """Every bar cell types its BAR_STYLES light colour inline and carries the
    ``bar-<name>`` class, which dark mode recolours."""
    html = _render("weekly_recap")
    dark = _media_block(html, "prefers-color-scheme: dark")
    cells = [
        (name, style)
        for classes, style in re.findall(r'<td class="([^"]*)" style="([^"]*)"', _load_bar(html))
        for name in re.findall(r"\bbar-(track|band|in-range|out-range)\b", classes)
    ]
    assert {name for name, _ in cells} == {"track", "band", "in-range"}
    for name, style in cells:
        assert _style(style)["background"] == BAR_STYLES[name].light, name
    for name, shade in BAR_STYLES.items():
        rule = re.search(r"\.bar-" + re.escape(name) + r"\s*\{([^}]*)\}", dark)
        assert rule and f"background:{shade.dark} !important" in rule.group(1), name


def _low_aerobic(value: float, low: float, high: float) -> list[dict[str, Any]]:
    """A week's health snapshots whose load focus holds one Low aerobic value and target."""
    focus = {"aerobic_low": value, "aerobic_low_target_min": low, "aerobic_low_target_max": high}
    return [{"snapshot_date": "2026-11-08", "load_focus": focus}]


def _low_aerobic_bar(value: float, low: float, high: float) -> LoadBar:
    (row,) = load_rows(_low_aerobic(value, low, high))
    assert row.bar
    return row.bar


def test_a_value_outside_its_target_fills_in_the_out_of_range_colour() -> None:
    with patch("mycoach.email.sender.send_email", return_value=True) as mock_send:
        sender.send_weekly_recap(
            RECAP_NOTES,
            "2026-11-09",
            _settings(),
            adherence=WEEK_2026_11_02_ADHERENCE,
            episodes=[],
            health_week=_low_aerobic(100, 300, 600),
        )
    bar = _load_bar(str(mock_send.call_args[0][2]))
    assert re.findall(r'<td class="bar-(in-range|out-range)"', bar) == ["out-range"]


def _segments(value: float, low: float, high: float) -> list[tuple[int, str, bool]]:
    """The load bar's (width %, layer behind, filled) for one Low aerobic value."""
    return [(s.width_pct, s.layer, s.filled) for s in _low_aerobic_bar(value, low, high).segments]


@pytest.mark.parametrize(
    ("value", "low", "high", "segments"),
    [
        # In range: the scale is 600 × 1.15 = 690, so the band is 43–87% and the
        # value 60%. The fill runs through the track and into the band.
        (
            412,
            300,
            600,
            [(43, "track", True), (17, "band", True), (27, "band", False), (13, "track", False)],
        ),
        # Under the target: the fill stops short of the band.
        (
            100,
            300,
            600,
            [(14, "track", True), (29, "track", False), (44, "band", False), (13, "track", False)],
        ),
        # Over the target: the scale is 700 × 1.15 = 805; the fill covers the band.
        (
            700,
            300,
            600,
            [(37, "track", True), (38, "band", True), (12, "track", True), (13, "track", False)],
        ),
        # Over the scale max (3 × the target's top): the fill is full and the band
        # keeps its width instead of shrinking to a sliver.
        (2400, 300, 600, [(17, "track", True), (16, "band", True), (67, "track", True)]),
        # A zero value: no fill at all.
        (0, 300, 600, [(43, "track", False), (44, "band", False), (13, "track", False)]),
        # A target from zero: the band starts at the track's start.
        (50, 0, 100, [(43, "band", True), (44, "band", False), (13, "track", False)]),
        # All zero: no division by zero, and the band is still 1% wide.
        (0, 0, 0, [(1, "band", False), (99, "track", False)]),
        # A value on a zero-width target: the scale is 345, the band is widened to
        # 87–88%, and the fill reaches through it.
        (300, 300, 300, [(87, "track", True), (1, "band", True), (12, "track", False)]),
        # A tiny value rounds to 0% but still shows a 1% fill.
        (
            1,
            300,
            600,
            [(1, "track", True), (42, "track", False), (44, "band", False), (13, "track", False)],
        ),
    ],
)
def test_the_load_bar_segments_are_computed_in_whole_percents(
    value: float, low: float, high: float, segments: list[tuple[int, str, bool]]
) -> None:
    assert _segments(value, low, high) == segments


@pytest.mark.parametrize(
    ("value", "in_range"), [(300, True), (600, True), (299, False), (601, False), (0, False)]
)
def test_the_fill_is_out_of_range_outside_the_target(value: float, in_range: bool) -> None:
    assert _low_aerobic_bar(value, 300, 600).in_range is in_range


def test_a_load_row_without_a_target_keeps_the_plain_value() -> None:
    (row,) = load_rows([{"snapshot_date": "2026-11-08", "load_focus": {"anaerobic": 19}}])
    assert (row.value, row.target, row.bar) == ("19", None, None)


def test_the_post_workout_actions_sit_between_the_hero_and_the_stat_grid() -> None:
    """#253: hero, then the Next time actions, then the stat grid, for every reader, so
    the first two actions show without scrolling at 390 x 844 (#230 user story 2)."""
    html = _render("post_workout")
    hero = html.index('class="px hero"')
    starts = [m.start() for m in re.finditer(r'class="px section', html)]
    assert hero < starts[0] < html.index("Next time") < starts[1]
    assert starts[1] < html.index('class="stat-grid"') < starts[2]
