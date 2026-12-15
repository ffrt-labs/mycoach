"""The screenshot comparison behind the visual suite (#308): which pixel changes fail a
screenshot, and the before, after and diff images it leaves for a reviewer."""

import io
from pathlib import Path

from PIL import Image

from e2e.visual.compare import MAX_DIFF_PIXELS, PIXEL_TOLERANCE, compare

WHITE, INK = (255, 255, 255), (28, 25, 23)


def _png(
    size: tuple[int, int] = (40, 30), paint: dict[tuple[int, int], tuple] | None = None
) -> bytes:
    image = Image.new("RGB", size, WHITE)
    for xy, colour in (paint or {}).items():
        image.putpixel(xy, colour)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _pixels(count: int, colour: tuple = INK) -> dict[tuple[int, int], tuple]:
    return {(i % 40, i // 40): colour for i in range(count)}


def test_identical_screenshots_match(tmp_path: Path) -> None:
    result = compare(_png(), _png(), tmp_path, "same")

    assert result.matches
    assert result.diff_pixels == 0
    assert list(tmp_path.iterdir()) == [], "nothing is written for a match"


def test_a_change_below_the_tolerance_is_antialiasing_noise(tmp_path: Path) -> None:
    faint = tuple(255 - PIXEL_TOLERANCE for _ in range(3))

    assert compare(_png(), _png(paint=_pixels(200, faint)), tmp_path, "noise").matches


def test_a_few_changed_pixels_pass_and_one_more_fails(tmp_path: Path) -> None:
    assert compare(_png(), _png(paint=_pixels(MAX_DIFF_PIXELS)), tmp_path, "few").matches

    result = compare(_png(), _png(paint=_pixels(MAX_DIFF_PIXELS + 1)), tmp_path, "more")

    assert not result.matches
    assert result.diff_pixels == MAX_DIFF_PIXELS + 1


def test_a_changed_colour_fails(tmp_path: Path) -> None:
    """A token change recolours a whole box: far more pixels than the allowance."""
    red = _png(paint=_pixels(400, (220, 38, 38)))

    assert not compare(_png(paint=_pixels(400, (22, 163, 74))), red, tmp_path, "colour").matches


def test_a_different_size_fails(tmp_path: Path) -> None:
    result = compare(_png((40, 30)), _png((40, 31)), tmp_path, "taller")

    assert not result.matches
    assert "40x30" in result.reason and "40x31" in result.reason


def test_a_mismatch_leaves_before_after_and_diff_images(tmp_path: Path) -> None:
    before, after = _png(), _png(paint=_pixels(400))

    result = compare(before, after, tmp_path, "gallery-phone-dark")

    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "gallery-phone-dark-after.png",
        "gallery-phone-dark-before.png",
        "gallery-phone-dark-diff.png",
    ]
    assert (tmp_path / "gallery-phone-dark-before.png").read_bytes() == before
    assert (tmp_path / "gallery-phone-dark-after.png").read_bytes() == after
    diff = Image.open(tmp_path / "gallery-phone-dark-diff.png").convert("RGB")
    assert diff.getpixel((0, 0)) == (255, 0, 0), "a changed pixel is red"
    assert diff.getpixel((39, 29)) != (255, 0, 0), "an unchanged one is not"
    assert result.artifacts == sorted(tmp_path.iterdir())


def test_a_size_mismatch_diff_covers_both_images(tmp_path: Path) -> None:
    compare(_png((40, 30)), _png((40, 50)), tmp_path, "grew")

    assert Image.open(tmp_path / "grew-diff.png").size == (40, 50)
