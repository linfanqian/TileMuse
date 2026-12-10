from random import Random

import pytest

from app.drawing import draw, placeables, tool_tiles
from app.generator import generate
from app.kits import ASSETS
from app.models import (
    BUILDING_SIZES,
    Animal,
    Building,
    Decor,
    GameMap,
    Ground,
    MapObject,
    Prop,
    Tile,
)
from app.spec import ObjectKind
from app.tiled import FIRST_GID, to_tiled
from app.tileset import load_tileset
from app.walkable import BLOCKING_KINDS, prop_cells

TILESET = load_tileset()
ENTRIES = {e.name: e for e in TILESET.catalog.entries}
SIZE = TILESET.catalog.tile_size
W, H = 9, 7
DOORS = {"top": (4, 0), "bottom": (4, H - 1), "left": (0, 3), "right": (W - 1, 3)}


def room() -> GameMap:
    """A walled room with a door on each wall, one object of each kind, a wall painted inside
    at (2, 2), and a door tile inside at (6, 2)."""
    tiles = [
        [Tile.WALL if x in (0, W - 1) or y in (0, H - 1) else Tile.FLOOR for x in range(W)]
        for y in range(H)
    ]
    for x, y in DOORS.values():
        tiles[y][x] = Tile.DOOR
    tiles[2][2] = Tile.WALL
    tiles[2][6] = Tile.DOOR
    objects = [MapObject(kind=kind.value, x=1 + i, y=4) for i, kind in enumerate(ObjectKind)]
    return GameMap(width=W, height=H, tiles=tiles, objects=objects)


def gids(name: str) -> list[int]:
    entry = ENTRIES[name]
    return [FIRST_GID + part for part in entry.parts or [entry.id]]


def group(out: dict, name: str) -> dict:
    """The layer called `name`."""
    return next(layer for layer in out["layers"] if layer["name"] == name)


def layer(out: dict, name: str) -> list[list[int]]:
    found = group(out, name)
    width = found["width"]
    return [found["data"][i : i + width] for i in range(0, len(found["data"]), width)]


@pytest.mark.parametrize("kit_name", list(TILESET.kits))
def test_every_kit_draws_each_cell_with_its_tiles(kit_name):
    kit = TILESET.kits[kit_name]
    out = to_tiled(room(), kit_name)
    rows = len(gids(kit.walls["top"]))  # The top wall's height in tiles.
    shift = rows - 1
    floor, walls = layer(out, "floor"), layer(out, "walls")
    floor_gid = FIRST_GID + ENTRIES[kit.floor].id
    assert (out["width"], out["height"]) == (W, H + shift)
    assert out["tilewidth"] == out["tileheight"] == SIZE == 16

    # Floor everywhere, with the shadow row under a two-row top wall.
    for y, row in enumerate(floor):
        shadow = kit.floor_shadow_top and y == 1 + shift
        for x, gid in enumerate(row):
            if shadow and 0 < x < W - 1:
                assert gid == gids(kit.floor_shadow_top)[0], (x, y)
            elif kit.grass:
                assert gid in {FIRST_GID + ENTRIES[name].id for name in kit.grass}, (x, y)
            else:
                assert gid == floor_gid, (x, y)

    def column(x: int, y: int, count: int) -> list[int]:
        return [walls[y + i][x] for i in range(count)]

    # Corners and the top wall fill every top-wall row; other walls take one row.
    assert column(0, 0, rows) == gids(kit.walls["corner_tl"])
    assert column(W - 1, 0, rows) == gids(kit.walls["corner_tr"])
    assert column(2, 0, rows) == gids(kit.walls["top"])
    assert walls[H - 1 + shift][0] == gids(kit.walls["corner_bl"])[0]
    assert walls[H - 1 + shift][W - 1] == gids(kit.walls["corner_br"])[0]
    assert walls[H - 1 + shift][1] == gids(kit.walls["bottom"])[0]
    assert walls[1 + shift][0] == gids(kit.walls["left"])[0]
    assert walls[1 + shift][W - 1] == gids(kit.walls["right"])[0]
    if kit.face_end_left:
        assert walls[1][1] == gids(kit.face_end_left)[0]
        assert walls[1][W - 2] == gids(kit.face_end_right)[0]

    # Each door is centered on its map cell. The middle of an opening shows the floor.
    for side, (x, y) in DOORS.items():
        parts = [0 if gid == floor_gid else gid for gid in gids(kit.doors[side])]
        width, tall = ENTRIES[kit.doors[side]].footprint
        if side in ("top", "bottom"):
            drawn = walls[y + shift][x - width // 2 : x - width // 2 + width]
        else:
            drawn = column(x, y + shift - tall // 2, tall)
        assert drawn == parts, side
    if shift:  # Above a top door, the top wall's upper rows stay.
        assert walls[0][DOORS["top"][0]] == gids(kit.walls["top"])[0]

    # A wall painted inside uses the bottom piece; a door tile inside draws nothing.
    assert walls[2 + shift][2] == gids(kit.walls["bottom"])[0]
    assert walls[2 + shift][6] == 0
    assert all(walls[y][x] == 0 for y in range(2 + shift, H - 1 + shift) for x in (3, 4, 5))

    # Each object is a tile object on its cell. A tile object's y is its bottom edge.
    objects = group(out, "objects")["objects"]
    for obj, kind in zip(objects, ObjectKind, strict=True):
        assert obj["type"] == kind.value
        if kind in kit.objects:
            assert obj["gid"] in {gids(name)[0] for name in kit.objects[kind]}
            assert obj["y"] == (4 + shift + 1) * SIZE
        else:
            assert "gid" not in obj
            assert obj["y"] == (4 + shift) * SIZE
    assert [obj["x"] for obj in objects] == [(1 + i) * SIZE for i in range(len(ObjectKind))]

    # Every gid points at a tile on the sheet, and object ids count up from 1.
    last_gid = FIRST_GID + out["tilesets"][0]["tilecount"] - 1
    for name in ("floor", "walls"):
        assert all(0 <= gid <= last_gid for row in layer(out, name) for gid in row)
    assert all(FIRST_GID <= obj["gid"] <= last_gid for obj in objects if "gid" in obj)
    assert [obj["id"] for obj in objects] == list(range(1, len(ObjectKind) + 1))


@pytest.mark.parametrize("kit_name", list(TILESET.kits))
def test_each_door_that_leads_out_is_marked(kit_name):
    out = to_tiled(room(), kit_name)
    shift = out["height"] - H
    doors = group(out, "doors")
    assert doors["type"] == "objectgroup"
    # One door object on each outer door's cell. The door tile inside the room isn't one.
    marked = {(obj["x"] // SIZE, obj["y"] // SIZE - shift) for obj in doors["objects"]}
    assert marked == set(DOORS.values())
    for obj in doors["objects"]:
        assert (obj["name"], obj["type"]) == ("door", "door")
        assert (obj["width"], obj["height"]) == (SIZE, SIZE)
        assert "gid" not in obj  # A plain rectangle, so its y is its top edge.
    # Object ids go on from the objects layer's, and stay unique.
    first_door = len(ObjectKind) + 1
    assert [obj["id"] for obj in doors["objects"]] == list(range(first_door, first_door + 4))
    assert out["nextobjectid"] == first_door + 4
    assert out["nextlayerid"] == 7


@pytest.mark.parametrize("kit_name", list(TILESET.kits))
def test_tiles_that_block_movement_say_so(kit_name):
    out = to_tiled(room(), kit_name)
    shift = out["height"] - H
    (tileset,) = out["tilesets"]
    blocking = set()
    for tile in tileset["tiles"]:
        if "properties" in tile:
            assert tile["properties"] == [{"name": "blocking", "type": "bool", "value": True}]
            blocking.add(tileset["firstgid"] + tile["id"])

    # Floor never blocks. Every wall tile does, door ends included, but not a door's own cell.
    assert not blocking & {gid for row in layer(out, "floor") for gid in row}
    door_cells = {(x, y + shift) for x, y in DOORS.values()}
    for y, row in enumerate(layer(out, "walls")):
        for x, gid in enumerate(row):
            if gid:
                assert (gid in blocking) == ((x, y) not in door_cells), (x, y)

    # Objects block just as they do for the generator and the validator.
    for obj in group(out, "objects")["objects"]:
        if "gid" in obj:
            assert (obj["gid"] in blocking) == (ObjectKind(obj["type"]) in BLOCKING_KINDS), obj[
                "type"
            ]


def test_tileset_points_at_the_sheet():
    (tileset,) = to_tiled(room(), "town")["tilesets"]
    catalog = TILESET.catalog
    assert (ASSETS / tileset["image"]).is_file()
    assert tileset["firstgid"] == FIRST_GID
    assert (tileset["columns"], tileset["tilecount"]) == (
        catalog.columns,
        catalog.columns * catalog.rows,
    )
    assert (tileset["imagewidth"], tileset["imageheight"]) == (192, 704)


def test_unknown_object_kind_stays_a_plain_object():
    game_map = room().model_copy(update={"objects": [MapObject(kind="statue", x=3, y=2)]})
    (obj,) = group(to_tiled(game_map, "dungeon"), "objects")["objects"]
    assert "gid" not in obj
    assert (obj["type"], obj["x"], obj["y"]) == ("statue", 3 * SIZE, (2 + 1) * SIZE)


@pytest.mark.parametrize("kit_name", list(TILESET.kits))
@pytest.mark.parametrize(
    "tiles",
    [
        [[Tile.DOOR]],
        [[Tile.WALL, Tile.DOOR], [Tile.DOOR, Tile.FLOOR]],
        [[Tile.DOOR] * 4] * 4,
        [[Tile.FLOOR] * 5] * 3,
        [[Tile.VOID] * 3] * 3,
        [[Tile.VOID, Tile.DOOR, Tile.VOID], [Tile.DOOR, Tile.WALL, Tile.DOOR]],
    ],
    ids=["1x1 door", "2x2", "all doors", "no walls", "all void", "doors between void"],
)
def test_odd_edited_maps_still_export(kit_name, tiles):
    # The editor can paint any tile anywhere, so export must not assume a walled room.
    game_map = GameMap(width=len(tiles[0]), height=len(tiles), tiles=tiles)
    out = to_tiled(game_map, kit_name)
    assert len(layer(out, "walls")) == out["height"]


@pytest.mark.parametrize("kit_name", list(TILESET.kits))
def test_void_cells_export_empty(kit_name):
    # An L-shaped room: the top-right 4x3 corner is void, and a door leads out of the notch.
    game_map = room()
    void = {(x, y) for x in range(5, W) for y in range(3)}
    for x, y in void:
        game_map.tiles[y][x] = Tile.VOID
    for y in (1, 2):
        game_map.tiles[y][4] = Tile.WALL
    for x in range(5, W):
        game_map.tiles[3][x] = Tile.WALL
    game_map.tiles[3][6] = Tile.DOOR
    out = to_tiled(game_map, kit_name)
    shift = out["height"] - H
    floor, walls = layer(out, "floor"), layer(out, "walls")
    # Void draws nothing, except where the tall top wall of row 3 rises into it.
    for x, y in void:
        if y + shift < 3:
            assert floor[y + shift][x] == 0, (x, y)
            assert walls[y + shift][x] == 0, (x, y)
        else:
            assert floor[y + shift][x] != 0, (x, y)
    assert all(floor[row][x] == 0 for row in range(shift) for x in range(5, W))
    doors = [(o["x"] // SIZE, o["y"] // SIZE - shift) for o in group(out, "doors")["objects"]]
    assert (6, 3) in doors
    assert (4, 0) in doors


@pytest.mark.parametrize("kit_name", list(TILESET.kits))
def test_each_tool_shows_the_tiles_it_paints(kit_name):
    tools = tool_tiles(kit_name)
    drawing = draw(room(), kit_name)
    shift = drawing.shift
    assert tools["wall"] == [drawing.walls[2 + shift][2]]  # The wall painted inside at (2, 2).
    # The top door's whole opening, as drawn on its row. A floor part shows the floor there.
    x, y = DOORS["top"]
    door = drawing.walls[y + shift][x - len(tools["door"]) // 2 :][: len(tools["door"])]
    floor_id = drawing.floor[H - 2 + shift][3]
    assert door == [None if tile == floor_id else tile for tile in tools["door"]]
    for side in ("bottom", "left", "right"):
        x, y = DOORS[side]
        parts = tools[f"door_{side}"]
        if side == "bottom":
            door = drawing.walls[y + shift][x - len(parts) // 2 :][: len(parts)]
        else:
            door = [drawing.walls[y + shift - len(parts) // 2 + i][x] for i in range(len(parts))]
        assert door == [None if tile == floor_id else tile for tile in parts], side
    kit = TILESET.kits[kit_name]
    ids = {e.name: e.id for e in TILESET.catalog.entries}
    for obj in drawing.objects:
        kind = ObjectKind(obj.kind)
        if kind in kit.objects:
            assert obj.tile in {ids[name] for name in kit.objects[kind]}
            assert tools[obj.kind] == [ids[kit.objects[kind][0]]]
        else:
            assert obj.tile is None
    brushes = {
        name
        for name, has in (
            ("grass", kit.grass),
            ("dirt", kit.grass and kit.dirt),
            ("tilled", kit.grass and kit.tilled),
            ("paved", kit.grass and kit.paving),
        )
        if has
    }
    doors = {"door", "door_bottom", "door_left", "door_right"}
    assert set(tools) == {"wall", *doors, *(kind.value for kind in kit.objects), *brushes}


@pytest.mark.parametrize("kit_name", list(TILESET.kits))
def test_each_placeable_shows_the_tiles_it_draws(kit_name):
    kit = TILESET.kits[kit_name]
    from app.api import _zone_layouts

    listed = placeables(kit_name, _zone_layouts(kit_name))
    fills = {z.fill for z in kit.zones.values()}
    buildings = [k for k in BUILDING_SIZES if k in fills]
    assert [(p.layer, p.kind) for p in listed] == [
        *(("object", k.value) for k, names in kit.objects.items() for _ in names),
        *(("building", k) for k in buildings),
        *(("animal", k) for k in kit.animals),
        *(("zone", k) for k, z in kit.zones.items() if z.fill not in BUILDING_SIZES),
        *(("prop", k) for k in kit.props),
        *(("decor", k) for k in kit.decor),
    ]
    ids = {e.name: e.id for e in TILESET.catalog.entries}
    floor = [[Tile.FLOOR] * W for _ in range(H)]
    for p in listed:
        x, y = 2, 2
        layer = "scenery"
        if p.layer == "object":
            game_map = GameMap(
                width=W,
                height=H,
                tiles=floor,
                objects=[MapObject(kind=p.kind, x=x, y=y, variant=p.variant)],
            )
            assert p.blocking == (p.kind in BLOCKING_KINDS)
            drawn = [o.tile for o in draw(game_map, kit_name).objects]
            variants = {ids[name] for name in kit.objects[ObjectKind(p.kind)]}
            assert p.size == (1, 1) and drawn == p.tiles and drawn[0] in variants, p.kind
            continue
        if p.layer == "building":
            smallest, largest = BUILDING_SIZES[p.kind]
            assert (p.smallest, p.largest) == (smallest, largest)
            assert all(lo <= n <= hi for n, lo, hi in zip(p.size, smallest, largest, strict=True))
            w, h = p.size
            x, y = 0, 0  # Where the list draws it, so its roof vent is in the same place.
            house = Building(kind=p.kind, x=x, y=y, width=w, height=h, door=w // 2)
            game_map = GameMap(width=W, height=H, tiles=floor, buildings=[house])
            drawing = draw(game_map, kit_name)
            drawn = [
                drawing.walls[y + dy + drawing.shift][x + dx]
                or drawing.floor[y + dy + drawing.shift][x + dx]
                for dy in range(h)
                for dx in range(w)
            ]
            assert drawn == p.tiles, p.kind
            continue
        if p.layer == "zone":
            layout = p.layout
            assert (layout.width, layout.height) == p.size
            assert layout.zones[0].kind == p.kind
            entry = TILESET.zone(kit_name, p.kind)
            assert (p.smallest, p.largest, p.shape) == (entry.smallest, entry.largest, entry.shape)
            assert p.blocking == any(
                q.kind in TILESET.blocking_props(kit_name) for q in layout.props
            ) or any(d.kind in TILESET.blocking_decor(kit_name) for d in layout.decor)
            drawing = draw(layout, kit_name)
            w, h = p.size
            drawn = [
                next(
                    layer[dy + drawing.shift][dx]
                    for layer in (drawing.walls, drawing.scenery, drawing.decor, drawing.floor)
                    if layer[dy + drawing.shift][dx] is not None
                )
                for dy in range(h)
                for dx in range(w)
            ]
            assert drawn == p.tiles, p.kind
            continue
        if p.layer == "animal":
            animal = Animal(kind=p.kind, x=x, y=y)
            game_map = GameMap(width=W, height=H, tiles=floor, animals=[animal])
            assert (p.size, p.blocking) == ((1, 1), False)
            layer = "decor"
        elif p.layer == "prop":
            game_map = GameMap(width=W, height=H, tiles=floor, props=[Prop(kind=p.kind, x=x, y=y)])
            assert p.size == TILESET.prop_sizes(kit_name)[p.kind]
            assert p.blocking == (p.kind in TILESET.blocking_props(kit_name))
        else:
            game_map = GameMap(width=W, height=H, tiles=floor, decor=[Decor(kind=p.kind, x=x, y=y)])
            assert p.size == (1, 1)
            assert p.blocking == (p.kind in TILESET.blocking_decor(kit_name))
        drawing = draw(game_map, kit_name)
        w, h = p.size
        drawn = [
            getattr(drawing, layer)[y + dy + drawing.shift][x + dx]
            for dy in range(h)
            for dx in range(w)
        ]
        assert drawn == p.tiles, p.kind


def test_a_zone_to_place_is_cut_from_a_map_it_fills_the_same_each_time():
    from app.api import _zone_layout, _zone_layouts

    (shrine,) = [z for z in _zone_layouts("dungeon") if z.zones[0].kind == "shrine"]
    w, h = TILESET.zone("dungeon", "shrine").size
    assert (shrine.width, shrine.height) == (w, h)
    assert shrine == _zone_layout.__wrapped__("dungeon", "shrine", w, h)
    zone = shrine.zones[0]
    assert sorted(zone.cells) == [(x, y) for x in range(w) for y in range(h)]
    sizes = TILESET.prop_sizes("dungeon")
    assert shrine.props and all(p.zone == 0 for p in shrine.props)
    assert {c for p in shrine.props for c in prop_cells([p], sizes)} <= set(zone.cells)
    mark = next(p for p in shrine.props if p.kind == "well")
    assert zone.reach[0] == (mark.x, mark.y)


@pytest.mark.parametrize("kit_name", list(TILESET.kits))
def test_every_kit_has_zones_to_place(kit_name):
    from app.api import _zone_layouts

    zones = [p for p in placeables(kit_name, _zone_layouts(kit_name)) if p.layer == "zone"]
    assert len(zones) >= 2
    things = [(len(p.layout.props) + len(p.layout.decor) + len(p.layout.crops)) for p in zones]
    assert all(n >= 1 for n in things), [p.kind for p in zones]


def test_only_outdoor_kits_place_buildings_and_animals():
    layers = {name: {p.layer for p in placeables(name)} for name in TILESET.kits}
    assert {"building", "animal"} <= layers["town"]
    assert not {"building", "animal"} & layers["dungeon"]
    house, pen = (p for p in placeables("town") if p.layer == "building")
    assert (house.kind, house.size, len(house.tiles)) == ("house", (5, 3), 15)
    assert (pen.kind, pen.smallest) == ("pen", (3, 3))


@pytest.mark.parametrize("kit_name", [n for n, k in TILESET.kits.items() if k.grass])
def test_each_ground_brush_shows_the_ground_it_paints(kit_name):
    kit = TILESET.kits[kit_name]
    ground = [[Ground.GRASS] * 7 for _ in range(5)]
    ground[2][2] = Ground.DIRT
    ground[2][4] = Ground.TILLED
    tiles = [[Tile.FLOOR] * 7 for _ in range(5)]
    drawing = draw(GameMap(width=7, height=5, tiles=tiles, ground=ground), kit_name)
    tools, shift = tool_tiles(kit_name), drawing.shift
    ids = {e.name: e.id for e in TILESET.catalog.entries}
    assert tools["grass"][0] in {ids[name] for name in kit.grass}
    # Lone cells, with grass all around.
    assert tools["dirt"] == [drawing.floor[2 + shift][2]]
    if kit.tilled:
        assert tools["tilled"] == [drawing.floor[2 + shift][4]]


def test_a_house_exports_its_blocking_tiles_and_its_door():
    from app.models import Building

    tiles = [[Tile.FLOOR] * 7 for _ in range(5)]
    house = Building(x=1, y=1, width=4, height=3, door=1)
    out = to_tiled(GameMap(width=7, height=5, tiles=tiles, buildings=[house]), "town")
    shift = out["height"] - 5
    (tileset,) = out["tilesets"]
    blocking = {tileset["firstgid"] + tile["id"] for tile in tileset["tiles"]}
    walls = layer(out, "walls")
    for y in range(1, 4):
        for x in range(1, 5):
            gid = walls[y + shift][x]
            assert gid
            assert (gid in blocking) == ((x, y) != (2, 3)), (x, y)
    (door,) = group(out, "doors")["objects"]
    assert (door["type"], door["x"], door["y"]) == ("house_door", 2 * SIZE, (3 + shift) * SIZE)


def test_crops_export_on_the_decor_layer_without_blocking():
    from app.models import Crop, Ground

    tiles = [[Tile.FLOOR] * 3 for _ in range(2)]
    ground = [[Ground.GRASS, Ground.TILLED, Ground.GRASS] for _ in range(2)]
    crops = [Crop(plant="tomato", stage=2, x=1, y=0)]
    out = to_tiled(GameMap(width=3, height=2, tiles=tiles, ground=ground, crops=crops), "farm")
    (tileset,) = out["tilesets"]
    blocking = {tileset["firstgid"] + tile["id"] for tile in tileset["tiles"]}
    decor = layer(out, "decor")
    shift = out["height"] - 2
    assert decor[shift][1] and decor[shift][1] not in blocking
    assert layer(out, "floor")[shift][1] not in blocking


def test_a_pen_exports_a_blocking_fence_a_gate_and_animals_that_do_not_block():
    from app.models import Animal, Building

    tiles = [[Tile.FLOOR] * 7 for _ in range(6)]
    pen = Building(kind="pen", x=1, y=1, width=5, height=4, door=2)
    cow = Animal(kind="cow", x=3, y=2)
    out = to_tiled(GameMap(width=7, height=6, tiles=tiles, buildings=[pen], animals=[cow]), "farm")
    shift = out["height"] - 6
    (tileset,) = out["tilesets"]
    blocking = {tileset["firstgid"] + tile["id"] for tile in tileset["tiles"]}
    walls = layer(out, "walls")
    for y in range(1, 5):
        for x in range(1, 6):
            gid = walls[y + shift][x]
            fence = (x in (1, 5) or y in (1, 4)) and (x, y) != (3, 4)
            assert bool(gid) == fence and (gid in blocking) == fence, (x, y)
    cow = layer(out, "decor")[2 + shift][3]
    assert cow and cow not in blocking
    (gate,) = group(out, "doors")["objects"]
    assert (gate["type"], gate["x"], gate["y"]) == ("pen_door", 3 * SIZE, (4 + shift) * SIZE)


def test_decor_exports_on_the_scenery_layer_and_only_blocking_decor_blocks():
    from app.models import Decor

    tiles = [[Tile.FLOOR] * 3 for _ in range(2)]
    decor = [Decor(kind="sprout", x=0, y=0), Decor(kind="boulder", x=2, y=1)]
    out = to_tiled(GameMap(width=3, height=2, tiles=tiles, decor=decor), "farm")
    assert [g["name"] for g in out["layers"]] == [
        "floor", "decor", "scenery", "walls", "objects", "doors"
    ]  # fmt: skip
    (tileset,) = out["tilesets"]
    blocking = {tileset["firstgid"] + tile["id"] for tile in tileset["tiles"]}
    scenery = layer(out, "scenery")
    shift = out["height"] - 2
    sprout, boulder = scenery[shift][0], scenery[1 + shift][2]
    assert sprout and sprout not in blocking
    assert boulder and boulder in blocking


def test_a_prop_exports_every_cell_and_blocks_on_each():
    from app.models import Prop

    tiles = [[Tile.FLOOR] * 4 for _ in range(3)]
    game_map = GameMap(width=4, height=3, tiles=tiles, props=[Prop(kind="grave", x=1, y=1)])
    out = to_tiled(game_map, "dungeon")
    (tileset,) = out["tilesets"]
    blocking = {tileset["firstgid"] + tile["id"] for tile in tileset["tiles"]}
    scenery = layer(out, "scenery")
    shift = out["height"] - 3
    column = [scenery[y + shift][1] for y in (1, 2)]
    assert column == [FIRST_GID + part for part in ENTRIES["grave_cross"].parts]
    assert all(gid in blocking for gid in column)
    table = to_tiled(
        game_map.model_copy(update={"props": [Prop(kind="work_table", x=0, y=0)]}), "factory"
    )
    shift = table["height"] - 3
    row = layer(table, "scenery")[shift][:3]
    assert row == [FIRST_GID + part for part in ENTRIES["work_table_long"].parts]


WANG_KITS = [n for n, k in TILESET.kits.items() if k.dirt_edges]


def _wang_sets(kit_name: str) -> dict[str, dict]:
    tiles = [[Tile.FLOOR] * 3 for _ in range(3)]
    tileset = to_tiled(GameMap(width=3, height=3, tiles=tiles), kit_name)["tilesets"][0]
    return {s["name"]: s for s in tileset["wangsets"]}


@pytest.mark.parametrize("kit_name", TILESET.kits)
def test_kits_with_dirt_edges_export_terrain_sets(kit_name):
    kit = TILESET.kits[kit_name]
    ids = {e.name: e.id for e in TILESET.catalog.entries}
    sets = _wang_sets(kit_name)
    assert set(sets) == ({"grass-dirt"} if kit.dirt_edges else set())
    for wang in sets.values():
        assert wang["type"] == "corner"
        tile_ids = [t["tileid"] for t in wang["wangtiles"]]
        assert len(tile_ids) == len(set(tile_ids))
    if kit.dirt_edges:
        # Corners go top-right, bottom-right, bottom-left, top-left; 1 is grass, 2 dirt.
        dirt = {t["tileid"]: t["wangid"] for t in sets["grass-dirt"]["wangtiles"]}
        assert [c["name"] for c in sets["grass-dirt"]["colors"]] == ["grass", "dirt"]
        assert all(dirt[ids[name]] == [0, 1, 0, 1, 0, 1, 0, 1] for name in kit.grass)
        assert dirt[ids[kit.dirt]] == [0, 2, 0, 2, 0, 2, 0, 2]
        assert dirt[ids[kit.dirt_edges["t"]]] == [0, 1, 0, 2, 0, 2, 0, 1]
        assert dirt[ids[kit.dirt_edges["br"]]] == [0, 1, 0, 1, 0, 1, 0, 2]
        assert dirt[ids[kit.dirt_edges["inner_bl"]]] == [0, 2, 0, 2, 0, 1, 0, 2]
        assert len(dirt) == len(set(kit.grass)) + 1 + len(kit.dirt_edges)


def _corners(cells: list[list[bool]], x: int, y: int) -> list[bool]:
    """Whether each corner of a cell is inside the terrain, as Tiled's terrain brush sees it:
    a corner is inside when every cell around it is. Cells off the drawing count as inside."""

    def inside(cx: int, cy: int) -> bool:
        return not (0 <= cy < len(cells) and 0 <= cx < len(cells[0])) or cells[cy][cx]

    return [
        all(inside(x + dx, y + dy) for dx in sx for dy in sy)
        for sx, sy in (((0, 1), (-1, 0)), ((0, 1), (0, 1)), ((-1, 0), (0, 1)), ((-1, 0), (-1, 0)))
    ]


@pytest.mark.parametrize("kit_name", WANG_KITS)
@pytest.mark.parametrize("seed", range(1, 7))
def test_the_terrain_sets_match_the_edges_tilemuse_draws(kit_name, seed, make_spec):
    """Each dirt tile in an export is the one Tiled's terrain brush picks for the same terrain:
    its corners are inside exactly where the cells around them are all dirt."""
    spec = make_spec(kit=kit_name, width=28, height=20, shape="organic", boundary="forest")
    assert _check_terrain(to_tiled(generate(spec, Random(seed)), kit_name), kit_name, "grass-dirt")


@pytest.mark.parametrize("kit_name", [n for n, k in TILESET.kits.items() if k.forest])
def test_on_a_forest_map_the_wall_tool_is_a_tree_and_a_door_frames_the_gap(kit_name):
    tools = tool_tiles(kit_name, "forest")
    kit = TILESET.kits[kit_name]
    drawing = draw(room().model_copy(update={"boundary": "forest"}), kit_name)
    assert tools["wall"] == [drawing.walls[2 + drawing.shift][2]]
    assert tools["wall"] == [ENTRIES[kit.forest["bottom"]].id]
    x, y = DOORS["top"]
    assert drawing.walls[y + drawing.shift][x] is None
    gap = ENTRIES[kit.grass[0] if kit.grass else kit.floor].id
    assert tools["door"] == [ENTRIES[kit.forest["top"]].id, gap, ENTRIES[kit.forest["top"]].id]
    for side in ("bottom", "left", "right"):
        wall = ENTRIES[kit.forest[side]].id
        assert tools[f"door_{side}"] == [wall, gap, wall]


@pytest.mark.parametrize("kit_name", [n for n, k in TILESET.kits.items() if k.dirt_edges])
def test_a_dirt_patch_with_a_hole_draws_every_dirt_piece_as_tiled_would(kit_name):
    ground = [[Ground.GRASS] * 8 for _ in range(8)]
    for y in range(1, 7):
        for x in range(1, 7):
            if not (3 <= x <= 4 and 3 <= y <= 4):
                ground[y][x] = Ground.DIRT
    tiles = [[Tile.FLOOR] * 8 for _ in range(8)]
    out = to_tiled(GameMap(width=8, height=8, tiles=tiles, ground=ground), kit_name)
    seen = _check_terrain(out, kit_name)
    kit = TILESET.kits[kit_name]
    ids = {e.name: e.id + FIRST_GID for e in TILESET.catalog.entries}
    assert {ids[name] for name in kit.dirt_edges.values()} <= seen


def _check_terrain(out: dict, kit_name: str, *only: str) -> set[int]:
    """Checks the export's dirt tiles (or only the named sets) against Tiled's terrain brush,
    and returns the gids it checked."""
    seen: set[int] = set()
    sets = {s["name"]: s for s in out["tilesets"][0]["wangsets"]}
    layers = {layer["name"]: layer for layer in out["layers"]}
    # Each set: the layer it's on, its color inside, and the one outside.
    for name, layer_name, inside, outside in (("grass-dirt", "floor", 2, 1),):
        if name not in sets or (only and name not in only):
            continue
        wang = {t["tileid"] + FIRST_GID: t["wangid"][1::2] for t in sets[name]["wangtiles"]}
        layer = layers[layer_name]
        w, h = layer["width"], layer["height"]
        rows = [layer["data"][y * w : (y + 1) * w] for y in range(h)]
        # A cell is inside when its tile has a corner inside. Off the map, the floor is
        # nothing, and counts as dirt, as the autotiler sees it.
        cells = [[inside in wang[g] if g in wang else g == 0 for g in row] for row in rows]
        checked = 0
        for y in range(h):
            for x in range(w):
                if rows[y][x] not in wang:
                    continue
                want = tuple(inside if c else outside for c in _corners(cells, x, y))
                # No piece has two opposite corners inside.
                if not want[0] == want[2] != want[1] == want[3]:
                    assert tuple(wang[rows[y][x]]) == want, (name, x, y)
                    seen.add(rows[y][x])
                    checked += 1
        # Most of a set's tiles are checked, not left out.
        drawn = sum(g in wang for row in rows for g in row)
        assert checked >= drawn / 2, name
    return seen


@pytest.mark.parametrize("kit_name", [n for n, k in TILESET.kits.items() if len(k.grass) > 1])
def test_the_terrain_brush_weights_grass_variants_as_the_kit_does(kit_name):
    grass = TILESET.kits[kit_name].grass
    tiles = [[Tile.FLOOR] * 3 for _ in range(3)]
    tileset = to_tiled(GameMap(width=3, height=3, tiles=tiles), kit_name)["tilesets"][0]
    weights = {t["id"]: t.get("probability", 1) for t in tileset["tiles"]}
    ids = {e.name: e.id for e in TILESET.catalog.entries}
    assert {name: weights[ids[name]] for name in grass} == {n: grass.count(n) for n in grass}
