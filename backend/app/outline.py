"""Seeded outlines for maps that aren't rectangles. Used by the generator.

An outline is a blob inside the map's bounding box: an ellipse whose radius wobbles with the
angle, clipped by the box, so some sides run flat along the box and others curve. Cells outside
it are void. The blob is then tidied so the room inside is one connected piece: a cell next to
the outside, diagonally included, is a wall, every other cell is floor, and floor never touches
the void. So the wall ring has no gaps: where the outline steps, its walls join side to side.
"""

import math
from collections import deque
from random import Random

from app.models import Tile
from app.walkable import Cell, neighbors, outside_sides, touches_outside

HARMONICS = range(2, 6)  # Lobes around the outline. 1 would only shift it off center.
WOBBLE = 0.3  # The radius stays within this fraction of the ellipse's.


def organic(width: int, height: int, rng: Random) -> list[list[Tile]]:
    """Tiles with a seeded organic outline: void outside, a one-cell wall ring, floor inside.
    The floor is one 4-connected piece; it may be empty on a very small map."""
    weights = [rng.random() / k for k in HARMONICS]
    scale = WOBBLE / sum(weights)
    waves = [
        (k, a * scale, rng.uniform(0, 2 * math.tau))
        for k, a in zip(HARMONICS, weights, strict=True)
    ]
    cx, cy = (width - 1) / 2, (height - 1) / 2
    rx, ry = width / 2, height / 2

    def inside(x: int, y: int) -> bool:
        dx, dy = (x - cx) / rx, (y - cy) / ry
        radius = 1 + sum(a * math.sin(k * math.atan2(dy, dx) + phase) for k, a, phase in waves)
        return dx * dx + dy * dy <= radius * radius

    blob = [
        [Tile.FLOOR if inside(x, y) else Tile.VOID for x in range(width)] for y in range(height)
    ]
    return tidy(blob)


def tidy(blob: list[list[Tile]]) -> list[list[Tile]]:
    """The blob's largest room, walled in. Its inside cells (no side outside) keep only their
    largest 4-connected piece, the map becomes that piece and the cells around it, the cells
    next to the outside become wall, and any floor cut off from the piece becomes wall."""
    h, w = len(blob), len(blob[0])
    inner = {
        (x, y)
        for y in range(h)
        for x in range(w)
        if blob[y][x] != Tile.VOID and not any(outside_sides(blob, (x, y)))
    }
    core = _largest_piece(inner)
    around = {
        (x + dx, y + dy)
        for x, y in core
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
        if 0 <= x + dx < w and 0 <= y + dy < h
    }
    tiles = [[Tile.FLOOR if (x, y) in around else Tile.VOID for x in range(w)] for y in range(h)]
    floor = set()
    for y in range(h):
        for x in range(w):
            if tiles[y][x] == Tile.FLOOR and touches_outside(tiles, (x, y)):
                tiles[y][x] = Tile.WALL
            elif tiles[y][x] == Tile.FLOOR:
                floor.add((x, y))
    room = _piece(floor, min(core)) if core else set()
    for x, y in floor - room:
        tiles[y][x] = Tile.WALL
    return tiles


def _largest_piece(cells: set[Cell]) -> set[Cell]:
    """The largest 4-connected piece of `cells`. Ties go to the one with the first cell in
    row-major order, so the result never depends on how a set iterates."""
    best: set[Cell] = set()
    seen: set[Cell] = set()
    for cell in sorted(cells, key=lambda c: (c[1], c[0])):
        if cell in seen:
            continue
        piece = _piece(cells, cell)
        seen |= piece
        if len(piece) > len(best):
            best = piece
    return best


def _piece(cells: set[Cell], start: Cell) -> set[Cell]:
    """The cells of `cells` 4-connected to `start`."""
    found = {start}
    queue = deque([start])
    while queue:
        for cell in neighbors(queue.popleft()):
            if cell in cells and cell not in found:
                found.add(cell)
                queue.append(cell)
    return found
