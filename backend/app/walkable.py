"""Where a player can walk, and the doors that lead out. Shared by the generator, the validator,
and the Tiled export."""

from collections import deque
from collections.abc import Collection, Mapping, Sequence

from app.models import Building, Decor, GameMap, Ground, Prop, Tile
from app.spec import ObjectKind

Cell = tuple[int, int]  # x, y
Size = tuple[int, int]  # width, height

BLOCKING_KINDS = {ObjectKind.COVER, ObjectKind.CHEST, ObjectKind.LIGHT}
WALKABLE = {Tile.FLOOR, Tile.DOOR}
# Tilled cells and crops at most this many cells apart, across and down, are one farm plot. A
# plot's rows have a row of grass between each two, and the generator keeps plots further apart.
FARM_GAP = 2


def building_walls(buildings: Collection[Building]) -> set[Cell]:
    """The cells buildings block: all of each one but its door, and a pen's yard."""
    return {
        (b.x + dx, b.y + dy)
        for b in buildings
        for dy in range(b.height)
        for dx in range(b.width)
        if (b.x + dx, b.y + dy) != b.door_cell() and not b.in_yard(b.x + dx, b.y + dy)
    }


def prop_cells(props: Collection[Prop], sizes: Mapping[str, Size]) -> set[Cell]:
    """The cells props cover: each one's footprint from its top-left cell, as `sizes` gives it
    by kind, or one cell for a kind `sizes` doesn't list."""
    return {
        (p.x + dx, p.y + dy)
        for p in props
        for w, h in [sizes.get(p.kind, (1, 1))]
        for dy in range(h)
        for dx in range(w)
    }


def shown_decor(game_map: GameMap, sizes: Mapping[str, Size]) -> list[Decor]:
    """The decor that shows: on open floor, with no object, animal, building, or prop on its cell.
    A pen's yard is open floor. `sizes` gives each prop kind's footprint."""
    taken = {(o.x, o.y) for o in game_map.objects} | {(a.x, a.y) for a in game_map.animals} | {
        (b.x + dx, b.y + dy) for b in game_map.buildings for dy in range(b.height)
        for dx in range(b.width) if not b.in_yard(b.x + dx, b.y + dy)
    } | prop_cells(game_map.props, sizes)  # fmt: skip
    return [
        d
        for d in game_map.decor
        if game_map.tiles[d.y][d.x] == Tile.FLOOR and (d.x, d.y) not in taken
    ]


def decor_blocks(
    game_map: GameMap, blocking: Collection[str], sizes: Mapping[str, Size]
) -> set[Cell]:
    """The cells decor of a `blocking` kind stands on, where it shows (see shown_decor)."""
    return {(d.x, d.y) for d in shown_decor(game_map, sizes) if d.kind in blocking}


def neighbors(cell: Cell) -> tuple[Cell, Cell, Cell, Cell]:
    """The cells a player can step to from `cell`: right, left, down, and up."""
    x, y = cell
    return (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)


def is_outside(tiles: Sequence[Sequence[Tile]], cell: Cell) -> bool:
    """True for a cell that isn't part of the map: beyond its edge, or void."""
    x, y = cell
    return not (0 <= y < len(tiles) and 0 <= x < len(tiles[y])) or tiles[y][x] == Tile.VOID


def interior(tiles: Sequence[Sequence[Tile]]) -> int:
    """How many map cells have no side outside: the tiles inside the outline, whatever is on
    them. For a rectangle, (width - 2) * (height - 2)."""
    return sum(
        not is_outside(tiles, (x, y)) and not any(outside_sides(tiles, (x, y)))
        for y, row in enumerate(tiles)
        for x in range(len(row))
    )


def touches_outside(tiles: Sequence[Sequence[Tile]], cell: Cell) -> bool:
    """True if any of the eight cells around `cell` is outside the map."""
    x, y = cell
    return any(
        is_outside(tiles, (x + dx, y + dy)) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy
    )


def outside_sides(tiles: Sequence[Sequence[Tile]], cell: Cell) -> tuple[bool, bool, bool, bool]:
    """Whether the cell above, below, left of, and right of `cell` is outside the map."""
    x, y = cell
    return (
        is_outside(tiles, (x, y - 1)),
        is_outside(tiles, (x, y + 1)),
        is_outside(tiles, (x - 1, y)),
        is_outside(tiles, (x + 1, y)),
    )


SIDES = ("top", "bottom", "left", "right")  # the order of `outside_sides`
SIDE_STEPS = ((0, -1), (0, 1), (-1, 0), (1, 0))


def door_way(tiles: Sequence[Sequence[Tile]], cell: Cell) -> tuple[str, list[Cell]] | None:
    """The side a door leads out of, and the void cells straight out from it to the map's edge:
    the first side in `SIDES` that faces the outside and whose way out doesn't run into the map
    again. None for a door inside the room or beside a hole."""
    x, y = cell
    for side, (dx, dy), out in zip(SIDES, SIDE_STEPS, outside_sides(tiles, cell), strict=True):
        if not out:
            continue
        way: list[Cell] = []
        cx, cy = x + dx, y + dy
        while 0 <= cy < len(tiles) and 0 <= cx < len(tiles[cy]) and tiles[cy][cx] == Tile.VOID:
            way.append((cx, cy))
            cx, cy = cx + dx, cy + dy
        if not (0 <= cy < len(tiles) and 0 <= cx < len(tiles[cy])):
            return side, way
    return None


def exits(tiles: Sequence[Sequence[Tile]]) -> list[Cell]:
    """Door tiles that lead out of the map, row by row: those with a way out (see door_way). A
    door tile inside the room, or beside a hole that runs back into the map, leads nowhere."""
    return [
        (x, y)
        for y, row in enumerate(tiles)
        for x, tile in enumerate(row)
        if tile == Tile.DOOR and door_way(tiles, (x, y))
    ]


def reachable(tiles: Sequence[Sequence[Tile]], blocked: Collection[Cell], start: Cell) -> set[Cell]:
    """Every cell a player at `start` can walk to with BFS, moving up, down, left, and right.
    Empty if no one can stand at `start`."""
    x, y = start
    if start in blocked or tiles[y][x] not in WALKABLE:
        return set()
    seen = {start}
    queue = deque([start])
    while queue:
        for cell in neighbors(queue.popleft()):
            nx, ny = cell
            if not (0 <= ny < len(tiles) and 0 <= nx < len(tiles[ny])):
                continue
            if cell not in seen and cell not in blocked and tiles[ny][nx] in WALKABLE:
                seen.add(cell)
                queue.append(cell)
    return seen


def farm_plots(game_map: GameMap) -> list[set[Cell]]:
    """The map's farm plots: its tilled floor and crops, in groups of cells at most FARM_GAP
    apart. Ordered by each plot's first cell, top row first."""
    tilled = {
        (x, y)
        for y, row in enumerate(game_map.ground or [])
        for x, g in enumerate(row)
        if g == Ground.TILLED and game_map.tiles[y][x] == Tile.FLOOR
    } | {(c.x, c.y) for c in game_map.crops if game_map.tiles[c.y][c.x] == Tile.FLOOR}
    plots: list[set[Cell]] = []
    for start in sorted(tilled, key=lambda c: (c[1], c[0])):
        if any(start in plot for plot in plots):
            continue
        plot, queue = {start}, deque([start])
        while queue:
            x, y = queue.popleft()
            for dy in range(-FARM_GAP, FARM_GAP + 1):
                for dx in range(-FARM_GAP, FARM_GAP + 1):
                    if (cell := (x + dx, y + dy)) in tilled and cell not in plot:
                        plot.add(cell)
                        queue.append(cell)
        plots.append(plot)
    return plots
