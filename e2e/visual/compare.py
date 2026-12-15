"""Compare a screenshot with its baseline, pixel by pixel (#308).

A pixel differs when any of its R, G, B channels moved by more than
``PIXEL_TOLERANCE``: smaller moves are rounding noise between two renders of the
same page. A screenshot fails when more than ``MAX_DIFF_PIXELS`` pixels differ, or
when its size changed. A token or template change moves far more pixels than that:
a recoloured chip alone is about 2,000.

On a failure, ``compare`` writes three PNGs into the artifacts directory:
``<name>-before.png`` (the baseline), ``<name>-after.png`` (this render) and
``<name>-diff.png`` (this render faded, the differing pixels in red). CI uploads them.
"""

import io
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops

PIXEL_TOLERANCE = 4
"""The largest move of one colour channel (0-255) that still counts as the same pixel."""

MAX_DIFF_PIXELS = 50
"""How many differing pixels a screenshot may have and still match."""

_RED = (255, 0, 0)


@dataclass(frozen=True)
class Comparison:
    matches: bool
    diff_pixels: int
    reason: str = ""
    artifacts: list[Path] = field(default_factory=list)


def _rgb(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png)).convert("RGB")


def _diff_mask(before: Image.Image, after: Image.Image) -> Image.Image:
    """A 1-bit mask over the larger of the two images: set where a pixel differs. Where
    only one image has pixels, they differ."""
    size = (max(before.width, after.width), max(before.height, after.height))
    a, b = Image.new("RGB", size, _RED), Image.new("RGB", size, (0, 0, 255))
    a.paste(before)
    b.paste(after)
    delta = ImageChops.difference(a, b)
    channels = [c.point(lambda v: 255 if v > PIXEL_TOLERANCE else 0) for c in delta.split()]
    mask = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    return mask.convert("1")


def _diff_image(after: Image.Image, mask: Image.Image) -> Image.Image:
    faded = Image.new("RGB", mask.size, (255, 255, 255))
    faded.paste(after)
    faded = Image.blend(faded, Image.new("RGB", mask.size, (255, 255, 255)), 0.7)
    faded.paste(Image.new("RGB", mask.size, _RED), mask=mask)
    return faded


def compare(before_png: bytes, after_png: bytes, artifacts: Path, name: str) -> Comparison:
    """Compare ``after_png`` (this render) with ``before_png`` (the baseline)."""
    before, after = _rgb(before_png), _rgb(after_png)
    mask = _diff_mask(before, after)
    diff_pixels = mask.convert("L").histogram()[255]
    if before.size != after.size:
        reason = f"size changed from {before.width}x{before.height} to {after.width}x{after.height}"
    elif diff_pixels > MAX_DIFF_PIXELS:
        reason = (
            f"{diff_pixels} pixels differ (allowed: {MAX_DIFF_PIXELS}, "
            f"each by more than {PIXEL_TOLERANCE}/255 in a channel)"
        )
    else:
        return Comparison(matches=True, diff_pixels=diff_pixels)
    artifacts.mkdir(parents=True, exist_ok=True)
    paths = [artifacts / f"{name}-{part}.png" for part in ("after", "before", "diff")]
    paths[0].write_bytes(after_png)
    paths[1].write_bytes(before_png)
    _diff_image(after, mask).save(paths[2], "PNG")
    return Comparison(matches=False, diff_pixels=diff_pixels, reason=reason, artifacts=paths)
