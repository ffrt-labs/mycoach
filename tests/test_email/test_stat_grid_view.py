"""The stat grid view (#276): one layout for the 600 px email, one for phones."""

from mycoach.email.workout_stats import Tile, stat_grid

TILES = [Tile(label, "1") for label in ("Score", "Slept", "HRV", "Resting HR", "Wake")]


def _labels(rows: list[list[Tile | None]]) -> list[list[str | None]]:
    return [[t.label if t else None for t in row] for row in rows]


def test_the_grid_sits_three_to_a_row_and_two_to_a_row_on_phones() -> None:
    grid = stat_grid(TILES)

    assert grid is not None
    assert _labels(grid.rows) == [["Score", "Slept", "HRV"], ["Resting HR", "Wake", None]]
    assert _labels(grid.phone_rows) == [["Score", "Slept"], ["HRV", "Resting HR"], ["Wake", None]]


def test_four_tiles_fill_two_full_phone_rows() -> None:
    grid = stat_grid(TILES[:4])

    assert grid is not None
    assert _labels(grid.phone_rows) == [["Score", "Slept"], ["HRV", "Resting HR"]]


def test_no_tiles_no_grid() -> None:
    assert stat_grid([]) is None
