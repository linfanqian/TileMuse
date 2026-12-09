from random import Random

import pytest

from app.models import Tile
from app.outline import organic, tidy
from app.walkable import outside_sides, reachable, touches_outside

SIZES = [(6, 6), (12, 9), (20, 14), (40, 30), (128, 16)]


def floor_of(tiles: list[list[Tile]]) -> set[tuple[int, int]]:
    return {(x, y) for y, row in enumerate(tiles) for x, t in enumerate(row) if t == Tile.FLOOR}


def test_same_seed_same_outline():
    assert organic(20, 14, Random(3)) == organic(20, 14, Random(3))
    assert organic(20, 14, Random(3)) != organic(20, 14, Random(4))


@pytest.mark.parametrize(("width", "height"), SIZES)
@pytest.mark.parametrize("seed", range(20))
def test_outline_is_one_walled_room(width, height, seed):
    tiles = organic(width, height, Random(seed))
    assert len(tiles) == height and all(len(row) == width for row in tiles)
    floor = floor_of(tiles)
    assert floor
    # One piece, and no floor touches the outside, not even at a corner: walls close it in.
    assert reachable(tiles, set(), min(floor)) == floor
    assert not any(any(outside_sides(tiles, cell)) for cell in floor)
    assert not any(touches_outside(tiles, cell) for cell in floor)
    # Every wall borders the floor, so there are no stray walls.
    for y, row in enumerate(tiles):
        for x, tile in enumerate(row):
            if tile == Tile.WALL:
                assert any((x + dx, y + dy) in floor for dx in (-1, 0, 1) for dy in (-1, 0, 1))


@pytest.mark.parametrize("seed", range(20))
def test_outline_is_not_a_rectangle(seed):
    tiles = organic(20, 14, Random(seed))
    assert any(Tile.VOID in row for row in tiles)


def test_tidy_keeps_the_largest_room_and_walls_off_the_rest():
    blob = [[Tile.VOID] * 9 for _ in range(5)]
    for x in range(0, 5):  # A 5x5 block: a 3x3 room.
        for y in range(5):
            blob[y][x] = Tile.FLOOR
    for x in range(6, 9):  # A 3x3 block: a 1x1 room, dropped.
        for y in range(3):
            blob[y][x] = Tile.FLOOR
    tiles = tidy(blob)
    assert floor_of(tiles) == {(x, y) for x in range(1, 4) for y in range(1, 4)}
    assert all(tiles[y][x] == Tile.VOID for x in range(5, 9) for y in range(5))


def test_tidy_of_a_blob_with_no_room_is_all_void():
    blob = [[Tile.FLOOR] * 2 for _ in range(2)]
    assert tidy(blob) == [[Tile.VOID] * 2 for _ in range(2)]
