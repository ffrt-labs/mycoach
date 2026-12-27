"""Render an email to a PNG in Chromium, the same way on every Linux machine (#308).

What makes two renders match:

- **The browser** is Playwright's Chromium headless shell, pinned by the ``playwright``
  version in ``uv.lock``; ``browser.txt`` records the build the baselines were taken
  with, and the suite fails on any other.
- **Fonts**: no web font is fetched and no system font is used for text. The emails'
  Google Fonts stylesheet (``design_tokens.FONT_STYLESHEET``) is answered with
  ``@font-face`` rules for the IBM Plex files vendored in ``fonts/`` (SIL OFL 1.1),
  the same families and weights Google would serve. Text drawn in any font from the
  machine (an emoji Plex lacks, or text the email sets no family for) is reported in
  ``Render.system_fonts``, and the suite fails on it.
- **No network**: every other request is aborted, so nothing leaves the machine.
- **Rasterising**: viewport width, a device scale factor of 1, sRGB, no LCD text, no
  font hinting, no GPU, no animations.
"""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mycoach.email.design_tokens import FONT_STYLESHEET, FONTS

HERE = Path(__file__).resolve().parent
FONTS_DIR = HERE / "fonts"
BROWSER_FILE = HERE / "browser.txt"

WIDTHS = {"desktop": 600, "phone": 344}
"""The email's own width, and the Gmail app's email area on the reference phone (#276)."""
SCHEMES = ("light", "dark")

FONT_HOST = "https://fonts.visual-suite.invalid/"
FACES = (
    ("IBM Plex Sans", 400, "IBMPlexSans-Regular.woff2"),
    ("IBM Plex Sans", 500, "IBMPlexSans-Medium.woff2"),
    ("IBM Plex Sans", 600, "IBMPlexSans-SemiBold.woff2"),
    ("IBM Plex Sans", 700, "IBMPlexSans-Bold.woff2"),
    ("IBM Plex Mono", 400, "IBMPlexMono-Regular.woff2"),
    ("IBM Plex Mono", 500, "IBMPlexMono-Medium.woff2"),
    ("IBM Plex Mono", 600, "IBMPlexMono-SemiBold.woff2"),
)
"""The weights ``FONT_STYLESHEET`` asks Google for, from the vendored files."""

FONT_CSS = "\n".join(
    f"@font-face {{ font-family: '{family}'; font-style: normal; font-weight: {weight}; "
    f"src: url({FONT_HOST}{file}) format('woff2'); }}"
    for family, weight, file in FACES
)

LAUNCH_ARGS = [
    "--font-render-hinting=none",
    "--disable-lcd-text",
    "--disable-font-subpixel-positioning",
    "--force-color-profile=srgb",
    "--disable-gpu",
]

# Every element's platform fonts, through the DevTools protocol: what Chromium really
# drew its text with, not what the CSS asked for.
_FONTS_USED = "CSS.getPlatformFontsForNode"

# The computed font family of every drawn text node (the spaces between chips too),
# with the text it was found on.
_TEXT_FAMILIES = """() => {
  const found = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const r = document.createRange();
    r.selectNodeContents(n);
    if (r.getClientRects().length)
      found.push([getComputedStyle(n.parentElement).fontFamily, n.data.trim()]);
  }
  return found;
}"""


def _family(stack: str) -> str:
    """A font stack as the browser and the tokens both write it: no quotes or spaces."""
    return re.sub(r"[\"'\s]", "", stack)


TOKEN_FAMILIES = {_family(stack) for stack in FONTS.values()}


@dataclass
class Render:
    png: bytes
    blocked: list[str] = field(default_factory=list)
    """Requests the page made that were aborted: none leave the machine."""
    system_fonts: set[str] = field(default_factory=set)
    """Fonts from the machine Chromium drew some text with, not a vendored web font:
    a glyph IBM Plex lacks (an emoji). They make the screenshot machine-dependent."""
    page_width: int = 0
    """How wide the page laid out: more than the viewport scrolls sideways (#312)."""
    untokenised: list[tuple[str, str]] = field(default_factory=list)
    """Text whose font family is no ``design_tokens.FONTS`` stack: (family, text) (#313)."""


def _route(blocked: list[str]) -> Callable[[Any], None]:
    def handle(route: Any) -> None:
        url = route.request.url
        if url == str(FONT_STYLESHEET):
            route.fulfill(status=200, content_type="text/css", body=FONT_CSS)
        elif url.startswith(FONT_HOST) and (FONTS_DIR / url[len(FONT_HOST) :]).is_file():
            route.fulfill(
                status=200,
                content_type="font/woff2",
                body=(FONTS_DIR / url[len(FONT_HOST) :]).read_bytes(),
            )
        else:
            blocked.append(url)
            route.abort("blockedbyclient")

    return handle


class Browser:
    """Chromium on a thread of its own: Playwright's sync API runs an event loop, and
    pytest-asyncio wants the main thread's."""

    def __init__(self) -> None:
        from playwright.sync_api import sync_playwright

        self._pool = ThreadPoolExecutor(max_workers=1)
        self._playwright = self._run(lambda: sync_playwright().start())
        self._chromium = self._run(lambda: self._playwright.chromium.launch(args=LAUNCH_ARGS))

    def _run(self, call: Callable[[], Any]) -> Any:
        return self._pool.submit(call).result()

    @property
    def version(self) -> str:
        """``chromium <version>``: what ``browser.txt`` pins."""
        return f"chromium {self._chromium.version}"

    def render(self, html: str, width: int, scheme: str) -> Render:
        """A full-page screenshot of ``html`` at ``width`` CSS px in ``scheme``."""
        return self._run(lambda: self._render(html, width, scheme))

    def _render(self, html: str, width: int, scheme: str) -> Render:
        context = self._chromium.new_context(
            viewport={"width": width, "height": 800},
            device_scale_factor=1,
            color_scheme=scheme,
            reduced_motion="reduce",
            locale="en-GB",
            timezone_id="Europe/London",
        )
        try:
            blocked: list[str] = []
            context.route("**/*", _route(blocked))
            page = context.new_page()
            page.set_content(html, wait_until="load")
            page.evaluate("document.fonts.ready.then(() => true)")
            png = page.screenshot(full_page=True, animations="disabled", caret="hide")
            return Render(
                png=png,
                blocked=blocked,
                system_fonts=self._system_fonts(context, page),
                page_width=page.evaluate("document.documentElement.scrollWidth"),
                untokenised=[
                    (family, text)
                    for family, text in page.evaluate(_TEXT_FAMILIES)
                    if _family(family) not in TOKEN_FAMILIES
                ],
            )
        finally:
            context.close()

    @staticmethod
    def _system_fonts(context: Any, page: Any) -> set[str]:
        cdp = context.new_cdp_session(page)
        cdp.send("DOM.enable")
        cdp.send("CSS.enable")
        root = cdp.send("DOM.getDocument", {"depth": -1})["root"]
        fonts: set[str] = set()
        stack = [root]
        while stack:
            node = stack.pop()
            stack.extend(node.get("children", []))
            if node.get("nodeType") == 1 and node.get("nodeName") not in ("HEAD", "STYLE"):
                used = cdp.send(_FONTS_USED, {"nodeId": node["nodeId"]})["fonts"]
                fonts.update(f["familyName"] for f in used if not f["isCustomFont"])
        return fonts

    def close(self) -> None:
        self._run(self._chromium.close)
        self._run(self._playwright.stop)
        self._pool.shutdown()
