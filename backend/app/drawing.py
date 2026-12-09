"""Map + kit -> the sheet tiles that draw it. Shared, so the exporter and the editor (through
`/api/draw`) draw a map the same way.

The drawing has five layers: floor, decor (crops and animals), scenery (scattered decor and
props), walls (doors included), and objects. A kit whose top wall is two tiles tall draws one
extra row at the top. So the drawing is one row taller than the map, and map row y is drawn at
row y + shift, where shift is 1 for those kits and 0 for the rest.

`tool_tiles` gives the tiles each editor tool paints, so the editor's palette shows the kit.

Rules, from the tileset README:
- The floor fills the whole drawing first, since some walls are see-through. A kit with ground
  tiles draws each cell's ground there instead: grass varied by a hash of the cell, so the same
  map always looks the same, or dirt. A dirt cell next to grass takes the edge piece for its
  grass sides; one with grass only at a corner takes an inner corner. Off-map and void neighbors
  count as dirt, so no edge is drawn along the map's edge. A dirt strip one cell wide has no
  piece and stays plain. Void cells have no floor, except where a tall top wall rises over them.
- A tilled cell takes the row piece for where its tilled neighbors are: an end or the middle of
  a row running down or across, or a lone patch. Kits without tilled pieces draw it as dirt.
  Tilled pieces have grass around the soil, so dirt counts tilled cells as grass.
- A prop draws its kit's tile on the scenery layer, every part of it from the prop's top-left
  cell, in kits with a tile for it. Decor under it is hidden.
- A crop draws its growth stage's tile on the decor layer, in kits with tiles for it, on floor
  or a door.
- Openings are three cells wide: a wall end, the floor, and a wall end. The middle stays empty
  on the walls layer, so the floor shows through.
- A top door goes on the lowest row of the top wall.
- A wall piece and a door's side come from which neighbors are outside the map, not from where
  the cell is, so the same rules draw any outline.
- A forest boundary, in a kit with forest pieces, draws trees over grass on every wall and void
  cell instead of walls. Tiny's tree pieces straddle cell edges and only join inside a whole
  rectangle, so the trees pack into rectangular clumps, each block of a fixed grid on its own:
  a change only repacks the blocks it touches. The cells no clump covers, and a few wall cells
  along the floor picked by a hash, take a lone tree, which gives the forest a ragged inner
  edge. A door's void cells straight out to the drawing's edge, on the side it leads out
  of, are a clearing, so the way out shows.
- A wall with the outside only at one diagonal, where the outline turns inward, is an inner
  corner, named for the corner its bend is in. Under a two-row top wall the bend is on the rim,
  one row up, over a face framed on the side the room is on.
- A wall with the room on every side uses the kit's bottom wall piece. A door tile inside the
  room leads nowhere, so it is drawn as floor.
"""

from typing import Literal, cast

from pydantic import BaseModel, ConfigDict

from app.models import BUILDING_SIZES, Building, BuildingKind, GameMap, Ground, Tile
from app.spec import ObjectKind
from app.tileset import (
    ForestPiece,
    Kind,
    Side,
    ThemeKit,
    TileEntry,
    TilledPiece,
    WallPiece,
    load_tileset,
)
from app.walkable import (
    BLOCKING_KINDS,
    SIDE_STEPS,
    door_way,
    is_outside,
    outside_sides,
    shown_decor,
)

Cell = tuple[int, int]  # x, y
Layer = list[list[int | None]]  # [y][x] sheet ids; None draws nothing


class DrawnObject(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: str
    x: int  # cell in the drawing
    y: int
    tile: int | None  # sheet id, or None for a kind the kit has no tile for


class Drawing(BaseModel):
    model_config = ConfigDict(frozen=True)

    width: int
    height: int
    shift: int  # map row y is drawn at row y + shift
    floor: Layer
    decor: Layer
    scenery: Layer
    walls: Layer
    objects: list[DrawnObject]


def draw(game_map: GameMap, kit_name: str) -> Drawing:
    tileset = load_tileset()
    kit = tileset.kits[kit_name]
    entries = {e.name: e for e in tileset.catalog.entries}
    w, h = game_map.width, game_map.height
    forest = game_map.boundary == "forest" and bool(kit.forest)
    shift = 0 if forest else entries[kit.walls["top"]].footprint[1] - 1
    height = h + shift
    tiles = game_map.tiles

    floor: Layer = [[entries[kit.floor].id] * w for _ in range(height)]
    if kit.grass:
        for y in range(h):
            for x in range(w):
                floor[y + shift][x] = _ground(kit, entries, game_map, x, y)
    for y in range(h):
        for x in range(w):
            if tiles[y][x] == Tile.VOID:
                # Void draws nothing, except under a tall top wall that rises into it.
                if not _overhung(tiles, x, y, shift):
                    floor[y + shift][x] = None
                if y == 0:
                    for row in range(shift):
                        if not _overhung(tiles, x, row - shift, shift):
                            floor[row][x] = None
            elif kit.floor_shadow_top and _under_top_wall(tiles, x, y):
                floor[y + shift][x] = entries[kit.floor_shadow_top].id

    decor: Layer = [[None] * w for _ in range(height)]
    for crop in game_map.crops:
        if crop.plant in kit.crops and tiles[crop.y][crop.x] in (Tile.FLOOR, Tile.DOOR):
            decor[crop.y + shift][crop.x] = entries[kit.crops[crop.plant][crop.stage - 1]].id

    scenery: Layer = [[None] * w for _ in range(height)]
    for d in shown_decor(game_map, tileset.prop_sizes(kit_name)):
        if d.kind in kit.decor:
            scenery[d.y + shift][d.x] = entries[kit.decor[d.kind]].id
    for prop in game_map.props:
        if prop.kind in kit.props:
            _place(scenery, prop.x, prop.y + shift, entries[kit.props[prop.kind]])

    walls: Layer = [[None] * w for _ in range(height)]
    if forest:
        _forest(floor, walls, kit, entries, game_map)
    for y in range(h if not forest else 0):
        for x in range(w):
            # A top door sits on the top wall's lowest row, so the rows above it are still wall.
            if tiles[y][x] == Tile.WALL or (
                tiles[y][x] == Tile.DOOR and _door_side(tiles, x, y) == "top"
            ):
                _wall(walls, kit, entries, tiles, x, y, shift)
    if shift:
        _face_ends(walls, kit, entries, tiles, shift)
    for y in range(h if not forest else 0):
        for x in range(w):
            if tiles[y][x] == Tile.DOOR:
                _door(walls, kit, entries, tiles, x, y, w, h, shift)

    for building in game_map.buildings:
        if building.kind == "pen":
            _pen(walls, decor, kit, entries, tiles, building, shift)
        else:
            _house(walls, kit, entries, building, shift)

    objects = [
        DrawnObject(
            kind=obj.kind,
            x=obj.x,
            y=obj.y + shift,
            tile=_object_tile(kit, entries, obj.kind),
        )
        for obj in game_map.objects
    ]
    return Drawing(
        width=w,
        height=height,
        shift=shift,
        floor=floor,
        decor=decor,
        scenery=scenery,
        walls=walls,
        objects=objects,
    )


def _house(
    walls: Layer, kit: ThemeKit, entries: dict[str, TileEntry], house: Building, shift: int
) -> None:
    """Draws a house: rows of roof, with a vent in its top row, over a row of eaves, over a
    front wall with the door and, every other cell out from it, a window."""
    w, h = house.width, house.height
    vent = 1 + _cell_hash(house.x, house.y) % (w - 2) if w > 2 else None

    def piece(col: int, row: int) -> str:
        left, right = col == 0, col == w - 1
        if row == h - 1:
            if col == house.door:
                return "door"
            if left or right:
                return "wall_l" if left else "wall_r"
            return "window" if (col - house.door) % 2 else "wall"
        if row == h - 2:
            return "eave_l" if left else "eave_r" if right else "eave"
        if row == 0 and col == vent:
            return "roof_vent"
        return "roof_l" if left else "roof_r" if right else "roof"

    for row in range(h):
        for col in range(w):
            x, y = house.x + col, house.y + row + shift
            name = piece(col, row)
            if kit.house:
                walls[y][x] = entries[kit.house[name]].id
            elif name != "door":
                walls[y][x] = entries[kit.walls["bottom"]].id


def _pen(
    walls: Layer,
    decor: Layer,
    kit: ThemeKit,
    entries: dict[str, TileEntry],
    tiles: list[list[Tile]],
    pen: Building,
    shift: int,
) -> None:
    """Draws a pen: the kit's walls around its edge, open at the gate with a post on each side,
    and its animals in the yard, except on cells painted off the floor."""
    w, h = pen.width, pen.height

    def piece(col: int, row: int) -> str | None:
        left, right, top, bottom = col == 0, col == w - 1, row == 0, row == h - 1
        if top or bottom:
            side = "t" if top else "b"
            if left or right:
                return kit.walls[f"corner_{side}{'l' if left else 'r'}"]
            if bottom and col == pen.door:
                return None
            if bottom and kit.gate_posts and abs(col - pen.door) == 1:
                return kit.gate_posts["left" if col < pen.door else "right"]
            return kit.walls["top" if top else "bottom"]
        if left or right:
            return kit.walls["left" if left else "right"]
        return None

    for row in range(h):
        for col in range(w):
            if name := piece(col, row):
                # A fence is one cell tall, so a tall top wall piece gives way to the bottom one.
                if tuple(entries[name].footprint) != (1, 1):
                    name = kit.walls["bottom"]
                walls[pen.y + row + shift][pen.x + col] = entries[name].id
    for animal in pen.animals:
        x, y = pen.x + animal.dx, pen.y + animal.dy
        if animal.kind in kit.animals and tiles[y][x] in (Tile.FLOOR, Tile.DOOR):
            decor[y + shift][x] = entries[kit.animals[animal.kind]].id


def _ground(kit: ThemeKit, entries: dict[str, TileEntry], game_map: GameMap, x: int, y: int) -> int:
    ground = game_map.ground
    if ground and ground[y][x] == Ground.TILLED:
        if kit.tilled:
            return entries[kit.tilled[_tilled_piece(game_map, x, y)]].id
        if kit.dirt:
            return entries[kit.dirt].id
    if ground and ground[y][x] == Ground.DIRT and kit.dirt:
        return entries[kit.dirt_edges.get(_dirt_piece(game_map, x, y), kit.dirt)].id
    return entries[kit.grass[_cell_hash(x, y) % len(kit.grass)]].id


def _dirt_piece(game_map: GameMap, x: int, y: int) -> str | None:
    """The dirt piece for a dirt cell, or None for plain dirt."""

    def grass(dx: int, dy: int) -> bool:
        nx, ny = x + dx, y + dy
        if is_outside(game_map.tiles, (nx, ny)):
            return False
        return game_map.ground is not None and game_map.ground[ny][nx] != Ground.DIRT

    up, down, left, right = grass(0, -1), grass(0, 1), grass(-1, 0), grass(1, 0)
    if (up and down) or (left and right):
        return None
    vertical = "t" if up else "b" if down else ""
    side = "l" if left else "r" if right else ""
    if vertical or side:
        return vertical + side
    for (dx, dy), corner in (((-1, -1), "tl"), ((1, -1), "tr"), ((-1, 1), "bl"), ((1, 1), "br")):
        if grass(dx, dy):
            return f"inner_{corner}"
    return None


def _tilled_piece(game_map: GameMap, x: int, y: int) -> TilledPiece:
    """The row piece for a tilled cell, from which of its neighbors are tilled too."""

    def tilled(dx: int, dy: int) -> bool:
        nx, ny = x + dx, y + dy
        ground = game_map.ground
        return (
            not is_outside(game_map.tiles, (nx, ny))
            and bool(ground)
            and (ground[ny][nx] == Ground.TILLED)
        )

    up, down, left, right = tilled(0, -1), tilled(0, 1), tilled(-1, 0), tilled(1, 0)
    if up or down:
        return "v" if up and down else "b" if up else "t"
    if left or right:
        return "h" if left and right else "r" if left else "l"
    return "single"


LONE_TREES = 4  # About one wall cell in this many along the floor gets a lone tree.
FOREST_BLOCK = 4  # Trees pack into clumps within blocks of this many cells across and down.


def _forest(
    floor: Layer, walls: Layer, kit: ThemeKit, entries: dict[str, TileEntry], game_map: GameMap
) -> None:
    tiles = game_map.tiles
    h, w = len(tiles), len(tiles[0])
    blocked = {(x, y) for y in range(h) for x in range(w) if tiles[y][x] in (Tile.WALL, Tile.VOID)}
    doors = {(x, y) for y in range(h) for x in range(w) if tiles[y][x] == Tile.DOOR}
    clearing = {cell for x, y in doors for cell in (door_way(tiles, (x, y)) or (None, []))[1]}
    near_door = {(x + dx, y + dy) for x, y in doors for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    lone = {
        (x, y)
        for x, y in blocked
        if tiles[y][x] == Tile.WALL
        and (x, y) not in near_door
        and _cell_hash(x, y) % LONE_TREES == 0
        and any(
            0 <= y + dy < h and 0 <= x + dx < w and tiles[y + dy][x + dx] == Tile.FLOOR
            for dx, dy in SIDE_STEPS
        )
    }
    pieces = _forest_clumps(blocked - clearing - lone)
    for x, y in sorted(blocked):
        floor[y][x] = entries[kit.grass[_cell_hash(x, y) % len(kit.grass)]].id
        if (x, y) in clearing:
            continue
        walls[y][x] = entries[kit.forest[pieces.get((x, y), "lone")]].id


def _forest_clumps(trees: set[Cell]) -> dict[Cell, ForestPiece]:
    """Packs the trees into rectangular clumps, at least 2 x 2, and gives each cell its clump's
    piece. Tiny's pieces only join inside one clump's 3 x 3 slice and edge to edge between
    clumps, with no inner corners, so the cells no clump covers are lone trees. Each block of
    the map's fixed grid packs on its own, so a change only repacks the blocks it touches."""
    blocks: dict[Cell, set[Cell]] = {}
    for x, y in trees:
        blocks.setdefault((x // FOREST_BLOCK, y // FOREST_BLOCK), set()).add((x, y))
    return {cell: piece for block in blocks.values() for cell, piece in _pack(block).items()}


def _pack(trees: set[Cell]) -> dict[Cell, ForestPiece]:
    """Packs one block's trees into clumps, greedily from the top left (see _forest_clumps)."""
    pieces: dict[Cell, ForestPiece] = {}
    for y0, x0 in sorted((y, x) for x, y in trees):
        if (x0, y0) in pieces:
            continue
        best = (0, 0, 0)
        width = 0
        while (x0 + width, y0) in trees and (x0 + width, y0) not in pieces:
            width += 1
            height = 1
            while all(
                (x, y0 + height) in trees and (x, y0 + height) not in pieces
                for x in range(x0, x0 + width)
            ):
                height += 1
            if width >= 2 and height >= 2 and width * height > best[0]:
                best = (width * height, width, height)
        _, width, height = best
        for y in range(y0, y0 + height):
            for x in range(x0, x0 + width):
                vertical = "t" if y == y0 else "b" if y == y0 + height - 1 else ""
                side = "l" if x == x0 else "r" if x == x0 + width - 1 else ""
                piece = vertical + side
                pieces[(x, y)] = cast(ForestPiece, "lone" if len(piece) == 2 else piece or "c")
    return pieces


def _cell_hash(x: int, y: int) -> int:
    """A well-mixed number for a cell, the same on every run: no RNG, so drawing stays a pure
    function of the map."""
    h = (x * 0x9E3779B1 ^ y * 0x85EBCA77) & 0xFFFFFFFF
    h = ((h ^ (h >> 16)) * 0x85EBCA6B) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 0xC2B2AE35) & 0xFFFFFFFF
    return h ^ (h >> 16)


def tool_tiles(kit_name: str) -> dict[str, list[int]]:
    """How each editor tool looks in this kit: the sheet ids it draws, left to right. A wall
    painted inside the room, a top door (its whole opening), a door on each other side
    (`door_bottom`, `door_left`, `door_right`, top to bottom on the sides), and one tile per
    object kind.
    Kits with ground add its brushes, grass, a lone dirt cell, and a lone tilled patch, and
    kits with forest pieces a lone tree. The editor offers those only where they're listed."""
    tileset = load_tileset()
    kit = tileset.kits[kit_name]
    entries = {e.name: e for e in tileset.catalog.entries}
    door = entries[kit.doors["top"]]
    return {
        "floor": [entries[kit.floor].id],
        "wall": [_lowest(entries[kit.walls["bottom"]])],
        "door": door.parts or [door.id],
        **{
            f"door_{side}": entries[kit.doors[side]].parts or [entries[kit.doors[side]].id]
            for side in ("bottom", "left", "right")
        },
        **{kind.value: [entries[name].id] for kind, name in kit.objects.items()},
        **({"grass": [entries[kit.grass[0]].id]} if kit.grass else {}),
        **({"dirt": [entries[kit.dirt].id]} if kit.grass and kit.dirt else {}),
        **({"tilled": [entries[kit.tilled["single"]].id]} if kit.grass and kit.tilled else {}),
        **({"forest": [entries[kit.forest["lone"]].id]} if kit.forest else {}),
    }


Size = tuple[int, int]


class Placeable(BaseModel):
    """Something the editor can place, as its kit draws it."""

    model_config = ConfigDict(frozen=True)

    kind: str
    layer: Literal["object", "building", "animal", "prop", "decor"]
    tiles: list[int]  # sheet ids, left to right and top to bottom, at its size
    size: Size  # width, height in cells; a building's size when placed by a click
    blocking: bool  # a building blocks only some of its cells: a house's walls, a pen's fence
    group: Kind | None = None  # a prop's or decor's tile's catalog kind, which the editor groups by
    smallest: Size | None = None  # a building's smallest and largest sizes
    largest: Size | None = None


def placeables(kit_name: str) -> list[Placeable]:
    """What this kit can place: its objects, its buildings, the animals its pens can hold, then
    its props and decor, in kits.yaml order. A kit has a building if one of its zones is filled
    with one."""
    tileset = load_tileset()
    kit = tileset.kits[kit_name]
    entries = {e.name: e for e in tileset.catalog.entries}
    listed = [
        Placeable(
            kind=kind.value,
            layer="object",
            tiles=[entries[name].id],
            size=(1, 1),
            blocking=kind in BLOCKING_KINDS,
        )
        for kind, name in kit.objects.items()
    ]
    for kind, (smallest, largest) in BUILDING_SIZES.items():
        zone = next((z.size for z in kit.zones.values() if z.fill == kind), None)
        if zone is None:
            continue
        # A building leaves its zone's last row in front of it.
        width, height = (
            min(max(n, low), high)
            for n, low, high in zip((zone[0], zone[1] - 1), smallest, largest, strict=True)
        )
        listed.append(
            Placeable(
                kind=kind,
                layer="building",
                tiles=_building_tiles(kit_name, kind, width, height),
                size=(width, height),
                blocking=True,
                smallest=smallest,
                largest=largest,
            )
        )
    if any(p.kind == "pen" for p in listed):
        listed += [
            Placeable(
                kind=kind, layer="animal", tiles=[entries[name].id], size=(1, 1), blocking=False
            )
            for kind, name in kit.animals.items()
        ]
    pieces = [("prop", k, n) for k, n in kit.props.items()]
    pieces += [("decor", k, n) for k, n in kit.decor.items()]
    listed += [
        Placeable(
            kind=kind,
            layer=layer,
            tiles=entries[name].parts or [entries[name].id],
            size=entries[name].footprint,
            blocking=entries[name].blocking,
            group=entries[name].kind,
        )
        for layer, kind, name in pieces
    ]
    return listed


def _building_tiles(kit_name: str, kind: BuildingKind, width: int, height: int) -> list[int]:
    """A building as the kit draws it on open floor, with its door in the middle of its bottom
    row: its walls, and the floor where it has none."""
    building = Building(kind=kind, x=0, y=0, width=width, height=height, door=width // 2)
    floor = [[Tile.FLOOR] * width for _ in range(height)]
    drawing = draw(GameMap(width=width, height=height, tiles=floor, buildings=[building]), kit_name)
    rows = drawing.walls[drawing.shift :], drawing.floor[drawing.shift :]
    return [
        next(t for t in (walls[x], floor[x]) if t is not None)
        for walls, floor in zip(*rows, strict=True)
        for x in range(width)
    ]


def _place(walls: Layer, x: int, y: int, entry: TileEntry) -> None:
    """Places an entry with its top-left tile at drawing cell (x, y), clipped to the drawing."""
    width = entry.footprint[0]
    for i, part in enumerate(entry.parts or [entry.id]):
        px, py = x + i % width, y + i // width
        if 0 <= py < len(walls) and 0 <= px < len(walls[py]):
            walls[py][px] = part


TOP_PIECES = ("top", "corner_tl", "corner_tr")


def _wall(
    walls: Layer,
    kit: ThemeKit,
    entries: dict[str, TileEntry],
    tiles: list[list[Tile]],
    x: int,
    y: int,
    shift: int,
) -> None:
    piece = _wall_piece(tiles, x, y)
    if piece in TOP_PIECES:
        # Fills every top-wall row: its lowest row is drawing row y + shift.
        _place(walls, x, y, entries[kit.walls[piece]])
        return
    if shift and piece in ("inner_bl", "inner_br") and tiles[y - 1][x] == Tile.WALL:
        # The outside is above, so the top wall's rim bends a row up, into the wall above, over
        # the end of its face.
        walls[y + shift - 1][x] = _lowest(entries[kit.walls[piece]])
        face = kit.inner_face_left if piece == "inner_bl" else kit.inner_face_right
        walls[y + shift][x] = entries[face].id if face else _lowest(entries[kit.walls["top"]])
        return
    # Below the top wall there is room for one row, so a tall piece gives only its lowest tile.
    walls[y + shift][x] = _lowest(entries[kit.walls[piece or "bottom"]])


def _lowest(entry: TileEntry) -> int:
    """The lowest-left tile of an entry, which is all of it that fits in one row."""
    width, tall = entry.footprint
    return (entry.parts or [entry.id])[(tall - 1) * width]


def _is_top_wall(tiles: list[list[Tile]], x: int, y: int) -> bool:
    """True for a top wall piece or a top door: what rises above its own cell when walls are
    tall."""
    if is_outside(tiles, (x, y)):
        return False
    if tiles[y][x] == Tile.DOOR:
        return _door_side(tiles, x, y) == "top"
    return tiles[y][x] == Tile.WALL and _wall_piece(tiles, x, y) in TOP_PIECES


def _overhung(tiles: list[list[Tile]], x: int, y: int, shift: int) -> bool:
    """True if a tall top wall in one of the `shift` cells below (x, y) is drawn over it."""
    return any(_is_top_wall(tiles, x, y + k) for k in range(1, shift + 1))


def _under_top_wall(tiles: list[list[Tile]], x: int, y: int) -> bool:
    """True for a cell inside the room just below a straight run of top wall or a top door,
    where the wall casts its shadow."""
    return (
        not any(outside_sides(tiles, (x, y)))
        and tiles[y - 1][x] in (Tile.WALL, Tile.DOOR)
        and outside_sides(tiles, (x, y - 1)) == (True, False, False, False)
    )


def _wall_piece(tiles: list[list[Tile]], x: int, y: int) -> WallPiece | None:
    """The kit wall piece for a cell, from which of its sides face the outside, or for a cell
    with none, which of its diagonals do. None for a cell inside the room."""
    top, bottom, left, right = outside_sides(tiles, (x, y))
    if top:
        return "corner_tl" if left else "corner_tr" if right else "top"
    if bottom:
        return "corner_bl" if left else "corner_br" if right else "bottom"
    if left:
        return "left"
    if right:
        return "right"
    bends = [piece for dx, dy, piece in INNER_CORNERS if is_outside(tiles, (x + dx, y + dy))]
    return bends[0] if len(bends) == 1 else None


# Each diagonal step to the outside, and the inner corner across from it.
INNER_CORNERS: tuple[tuple[int, int, WallPiece], ...] = (
    (-1, -1, "inner_br"),
    (1, -1, "inner_bl"),
    (-1, 1, "inner_tr"),
    (1, 1, "inner_tl"),
)


def _face_ends(
    walls: Layer, kit: ThemeKit, entries: dict[str, TileEntry], tiles: list[list[Tile]], shift: int
) -> None:
    """The ends of the lower row of a two-row top wall: a top wall cell next to a top corner's
    place. The right end wins on a cell that is both."""
    for y, row in enumerate(tiles):
        for x, tile in enumerate(row):
            if tile != Tile.WALL or _wall_piece(tiles, x, y) != "top":
                continue
            for name, corner, side in (
                (kit.face_end_left, x - 1, 2),
                (kit.face_end_right, x + 1, 3),
            ):
                sides = outside_sides(tiles, (corner, y))
                if name and sides[0] and sides[side]:
                    walls[y + shift][x] = entries[name].id


def _door(
    walls: Layer,
    kit: ThemeKit,
    entries: dict[str, TileEntry],
    tiles: list[list[Tile]],
    x: int,
    y: int,
    w: int,
    h: int,
    shift: int,
) -> None:
    """Draws the door centered on map cell (x, y). Its ends replace wall cells only."""
    side = _door_side(tiles, x, y)
    if side is None:
        return  # A door inside the room leads nowhere, so the floor shows.
    entry = entries[kit.doors[side]]
    width, tall = entry.footprint
    if side in ("top", "bottom"):
        cells = [(x - width // 2 + i, y) for i in range(width)]
    else:
        cells = [(x, y - tall // 2 + i) for i in range(tall)]
    floor_tile = entries[kit.floor].id
    for (mx, my), part in zip(cells, entry.parts or [entry.id], strict=True):
        if not (0 <= mx < w and 0 <= my < h):
            continue
        if (mx, my) == (x, y):
            walls[my + shift][mx] = None if part == floor_tile else part
        elif tiles[my][mx] == Tile.WALL:
            walls[my + shift][mx] = part


def _door_side(tiles: list[list[Tile]], x: int, y: int) -> Side | None:
    """The wall a door is in. None for a door that leads nowhere."""
    way = door_way(tiles, (x, y))
    return cast(Side, way[0]) if way else None


def _object_tile(kit: ThemeKit, entries: dict[str, TileEntry], kind: str) -> int | None:
    try:
        return entries[kit.objects[ObjectKind(kind)]].id
    except ValueError:
        return None  # Not a kind the spec knows, so the kit has no tile for it.
