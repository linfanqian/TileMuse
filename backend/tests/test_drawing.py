import hashlib
from random import Random

import pytest

from app.drawing import FOREST_BLOCK, draw
from app.generator import generate
from app.kits import read_kits
from app.models import GameMap, Ground, Tile
from app.tileset import load_tileset

# Golden drawings of generated maps, one per kit and size. Update only on an intended change to
# how maps are drawn.
GOLDEN: dict[tuple[str, int, int], str] = {
    ("dungeon", 8, 6): "df7d48939d0cfe1c4ea1cc3a316d0d842f6447653dae62f3a3fbb965e9a69709",
    ("dungeon", 16, 12): "1c66e681f113a15dab74c6bb3f4e06c61a5eef0f5adbe1c348fe56f01bdd5f81",
    ("dungeon", 5, 9): "10071a5aaa8fd7bb193bfd2bec656aa13f881d8bb4c03da3ee9e8f5c1b5a7666",
    ("factory", 8, 6): "dbf2a54c748ae9e2e76438566d5a3aaed005203810ec66a3f0780fbd5e6d1b1b",
    ("factory", 16, 12): "a29d44a5355d2c34a3316b775130056e8ca15998c275c7491cb0d3851d031ac3",
    ("factory", 5, 9): "40c1c5d1d2296a78d8d30d9dbcce8a9cabc1a1cfa676348323b16943ee7848c2",
    ("farm", 8, 6): "ac2a5e5457bdcf2690950c70ca4ca274ebc1d29333487e4c75a74643296386ee",
    ("farm", 16, 12): "0da03718ab03acef837fdcd264cf9057cc823f8f4d771336c8840549fa5e31ee",
    ("farm", 5, 9): "91200595bfaae17bab5c0a219b27fa4628667fb4de92442ce86e11b1457128ba",
    ("town", 8, 6): "ab47fb40c004bc1eedba5bd9507315ea3242ee0d5e40a778cc6c0b18099e1d5f",
    ("town", 16, 12): "651f28a1f77923d7a777700059795b048821f52a009c249570725af78a5efc62",
    ("town", 5, 9): "ecfc599cd1dbcd53fef63976717409b19221bf594c3dc1710469715117ae3370",
}


def digest(kit: str, width: int, height: int, make_spec, edits: bool = False) -> str:
    spec = make_spec(
        kit=kit,
        width=width,
        height=height,
        doors=4,
        objects=[
            {"kind": "player_spawn", "count": 1},
            {"kind": "guard", "count": 2},
            {"kind": "cover", "count": 3},
            {"kind": "chest", "count": 1},
            {"kind": "key", "count": 1},
            {"kind": "light", "count": 1},
        ],
    )
    game_map = generate(spec, Random(7))
    if edits:
        # Walls and a door painted inside the room, and a wall next to the top wall.
        for x, y, tile in (
            (2, 1, Tile.WALL),
            (2, 2, Tile.WALL),
            (4, 3, Tile.WALL),
            (3, 4, Tile.DOOR),
        ):
            game_map.tiles[y][x] = tile
    drawing = draw(game_map, kit)
    # These maps have no decor, so the scenery layer is empty; leaving it out keeps the goldens.
    return hashlib.sha256(drawing.model_dump_json(exclude={"scenery"}).encode()).hexdigest()


@pytest.mark.parametrize("kit", sorted(read_kits()))
@pytest.mark.parametrize("size", [(8, 6), (16, 12), (5, 9)])
def test_drawing_matches_golden(kit, size, make_spec):
    assert digest(kit, *size, make_spec) == GOLDEN[(kit, *size)]


EDITED_GOLDEN: dict[str, str] = {
    "dungeon": "2c136e669bb29acc2f559525839b4fa0735ff7385e4dde9e973ca15898214f09",
    "factory": "b841490f442f77b51177a89a2653f3e97453126e2c5c4deaba7c9c61a381cc97",
    "farm": "590aab632feff272d8fc101e051f642041e6b88f19de24f5ade7bec5bb3c0a29",
    "town": "b60b3401bec2a148508abd15fa713edbb89c1d2c1e7e235704e3b8eecfa74a6c",
}


@pytest.mark.parametrize("kit", sorted(read_kits()))
def test_edited_drawing_matches_golden(kit, make_spec):
    assert digest(kit, 16, 12, make_spec, edits=True) == EDITED_GOLDEN[kit]


def test_floor_next_to_the_void_casts_no_shadow():
    # A notch of void above floor at (2, 2): no wall there, so no shadow under it at (2, 3).
    tiles = [
        [Tile.WALL] * 6,
        *([Tile.WALL, *[Tile.FLOOR] * 4, Tile.WALL] for _ in range(4)),
        [Tile.WALL] * 6,
    ]
    tiles[0][2] = tiles[1][2] = Tile.VOID
    game_map = GameMap(width=6, height=6, tiles=tiles)
    drawing = draw(game_map, "dungeon")
    kit = load_tileset().kits["dungeon"]
    shadow = {e.name: e.id for e in load_tileset().catalog.entries}[kit.floor_shadow_top]
    assert drawing.floor[3 + drawing.shift][2] != shadow
    assert drawing.floor[1 + drawing.shift][4] == shadow


def test_outdoor_kits_vary_the_grass_and_draw_dirt():
    tiles = [[Tile.FLOOR] * 12 for _ in range(12)]
    ground = [[Ground.GRASS] * 12 for _ in range(12)]
    ground[5][5] = Ground.DIRT
    game_map = GameMap(width=12, height=12, tiles=tiles, ground=ground)
    kit = load_tileset().kits["town"]
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    floor = draw(game_map, "town").floor
    assert floor[5][5] == ids[kit.dirt]
    grass = {floor[y][x] for y in range(12) for x in range(12) if (x, y) != (5, 5)}
    assert grass == {ids[name] for name in kit.grass}
    assert draw(game_map, "town") == draw(game_map, "town")


def test_kits_without_ground_tiles_draw_their_floor_on_dirt():
    ground = [[Ground.DIRT] * 4 for _ in range(4)]
    game_map = GameMap(width=4, height=4, tiles=[[Tile.FLOOR] * 4 for _ in range(4)], ground=ground)
    floor_id = {e.name: e.id for e in load_tileset().catalog.entries}["sand_floor_a"]
    assert all(t == floor_id for row in draw(game_map, "dungeon").floor for t in row)


def dirt_floor(rows: list[str], kit: str = "town") -> list[list[str]]:
    """Draw a map whose ground is `#` for dirt and `.` for grass, `~` cells being void, and give
    back the name of each dirt cell's floor tile ("" for grass and void)."""
    tiles = [[Tile.VOID if c == "~" else Tile.FLOOR for c in row] for row in rows]
    ground = [[Ground.DIRT if c == "#" else Ground.GRASS for c in row] for row in rows]
    game_map = GameMap(width=len(rows[0]), height=len(rows), tiles=tiles, ground=ground)
    names = {e.id: e.name for e in load_tileset().catalog.entries}
    drawing = draw(game_map, kit)
    return [
        [names[drawing.floor[y + drawing.shift][x]] if c == "#" else "" for x, c in enumerate(row)]
        for y, row in enumerate(rows)
    ]


@pytest.mark.parametrize("kit", ["town", "farm"])
def test_a_dirt_patch_gets_edges_where_it_meets_grass(kit):
    floor = dirt_floor([".....", ".###.", ".###.", ".###.", "....."], kit)
    assert [row[1:4] for row in floor[1:4]] == [
        ["dirt_patch_tl", "dirt_patch_t", "dirt_patch_tr"],
        ["dirt_patch_l", "dirt_path", "dirt_patch_r"],
        ["dirt_patch_bl", "dirt_patch_b", "dirt_patch_br"],
    ]


def test_dirt_with_grass_only_at_a_corner_gets_an_inner_corner():
    floor = dirt_floor(["#####", "#.#.#", "#####", "#.#.#", "#####"])
    assert floor[0][0] == "dirt_patch_inner_br"  # grass at (1, 1), down-right of it
    assert floor[2][2] == "dirt_patch_inner_tl"  # four grass corners: the first wins
    assert floor[0][4] == "dirt_patch_inner_bl"
    assert floor[4][0] == "dirt_patch_inner_tr"
    assert floor[4][4] == "dirt_patch_inner_tl"


def test_dirt_draws_no_edge_along_the_map_or_the_void():
    floor = dirt_floor(["~###", "~###", "~###"])
    assert {name for row in floor for name in row if name} == {"dirt_path"}


def test_a_dirt_strip_one_cell_wide_stays_plain():
    floor = dirt_floor([".....", "#####", "....."])
    assert set(floor[1]) == {"dirt_path"}
    floor = dirt_floor([".#.", ".#.", ".#."])
    assert {row[1] for row in floor} == {"dirt_path"}


def test_kits_need_every_dirt_piece_or_none():
    from app.tileset import ThemeKit

    town = load_tileset().kits["town"].model_dump()
    with pytest.raises(ValueError, match="dirt piece"):
        ThemeKit.model_validate({**town, "dirt_edges": {"t": "dirt_patch_t"}})


def test_kits_with_forest_need_grass():
    from app.tileset import ThemeKit

    town = load_tileset().kits["town"].model_dump()
    with pytest.raises(ValueError, match="needs grass"):
        ThemeKit.model_validate({**town, "grass": []})


def forest_walls(rows: list[str]) -> list[list[str]]:
    """Draw a forest-edged town map from `.` floor, `#` wall, `+` door and `~` void, and give back
    the name of each cell's walls-layer tile ("" for none)."""
    codes = {".": Tile.FLOOR, "#": Tile.WALL, "+": Tile.DOOR, "~": Tile.VOID}
    tiles = [[codes[c] for c in row] for row in rows]
    game_map = GameMap(width=len(rows[0]), height=len(rows), tiles=tiles, boundary="forest")
    names = {e.id: e.name for e in load_tileset().catalog.entries if e.kind != "object"}
    names[{e.name: e.id for e in load_tileset().catalog.entries}["tree_small_green"]] = "lone"
    drawing = draw(game_map, "town")
    assert drawing.shift == 0
    return [["" if t is None else names[t] for t in row] for row in drawing.walls]


OPPOSITE = {"t": "b", "b": "t", "l": "r", "r": "l"}
STEPS = {"t": (0, -1), "b": (0, 1), "l": (-1, 0), "r": (1, 0)}


def cut_trees(walls: list[list[str]]) -> list[tuple[int, int]]:
    """The forest cells whose piece runs on into a neighbor that doesn't carry it on: Tiny's
    pieces only join inside one clump's slice, where each side a piece leaves open is either
    open ground or another clump's open side, and a clump's corners are lone trees."""
    h, w = len(walls), len(walls[0])
    cut = []
    for y in range(h):
        for x in range(w):
            name = walls[y][x]
            if not name.startswith("forest_green_"):
                continue
            opened = set(name.removeprefix("forest_green_")) - {"c"}
            for side, (dx, dy) in STEPS.items():
                if side in opened:
                    continue
                nx, ny = x + dx, y + dy
                other = walls[ny][nx] if 0 <= ny < h and 0 <= nx < w else ""
                joined = other.startswith("forest_green_") and OPPOSITE[side] not in other[13:]
                # Beside an open side, the clump's corner is a lone tree.
                if not joined and not (other == "lone" and opened):
                    cut.append((x, y))
    return cut


def test_forest_masses_take_clump_pieces_facing_the_floor():
    walls = forest_walls(["~~~~~~~", "~#####~", "~#...#~", "~#...#~", "~#####~", "~~~~~~~"])
    assert walls[2][1] in ("forest_green_r", "lone")
    assert walls[2][5] in ("forest_green_l", "lone")
    assert walls[4][3] in ("forest_green_t", "forest_green_b", "lone")
    assert all(name == "" for row in walls[2:4] for name in row[2:5])
    assert not cut_trees(walls)


def test_a_forest_block_is_one_clump_with_lone_trees_at_its_corners():
    # Void, so no ragged lone trees, and inside one block of the grid the trees pack in.
    walls = forest_walls(["~~~~..", "~~~~..", "~~~~..", "......", "......"])
    assert walls[0][0:4] == ["lone", "forest_green_t", "forest_green_t", "lone"]
    assert walls[1][0:4] == ["forest_green_l", "forest_green_c", "forest_green_c", "forest_green_r"]
    assert walls[2][0:4] == ["lone", "forest_green_b", "forest_green_b", "lone"]


def test_trees_pack_into_clumps_block_by_block():
    # One wide mass across two blocks of the grid: a clump in each.
    walls = forest_walls(["~~~~~~~~", "~~~~~~~~", "........"])
    assert walls[0] == ["lone", "forest_green_t", "forest_green_t", "lone"] * 2


def test_forest_pieces_have_no_corner_pieces():
    walls = forest_walls(["~~~~~~~", "~#####~", "~#...#~", "~#...#~", "~#####~", "~~~~~~~"])
    corners = {"forest_green_tl", "forest_green_tr", "forest_green_bl", "forest_green_br"}
    assert not corners & {name for row in walls for name in row}


@pytest.mark.parametrize("kit", ["town", "farm"])
@pytest.mark.parametrize("seed", range(1, 9))
def test_generated_forests_have_no_cut_trees(kit, seed, make_spec):
    spec = make_spec(kit=kit, width=28, height=20, shape="organic", boundary="forest")
    drawing = draw(generate(spec, Random(seed)), kit)
    names = {e.id: e.name for e in load_tileset().catalog.entries}
    lone = load_tileset().kits[kit].forest["lone"]
    walls = [
        ["" if t is None else "lone" if names[t] == lone else names[t] for t in row]
        for row in drawing.walls
    ]
    assert any(name.startswith("forest_green_") for row in walls for name in row)
    assert not cut_trees(walls)


def test_forest_draws_grass_under_the_void():
    rows = ["~~~~~", "~###~", "~#.#~", "~###~", "~~~~~"]
    tiles = [[{"~": Tile.VOID, "#": Tile.WALL, ".": Tile.FLOOR}[c] for c in r] for r in rows]
    game_map = GameMap(width=5, height=5, tiles=tiles, boundary="forest")
    grass = {e.id for e in load_tileset().catalog.entries if e.name.startswith("grass")}
    assert all(t in grass for row in draw(game_map, "town").floor for t in row)


def test_a_one_cell_forest_strip_is_a_lone_tree():
    walls = forest_walls([".....", "#####", "....."])
    assert set(walls[1]) == {"lone"}


def test_a_door_opens_a_clearing_out_to_the_edge():
    walls = forest_walls(["~~~~~~~", "~~~~~~~", "~##+##~", "~#...#~", "~#####~"])
    assert walls[0][3] == walls[1][3] == walls[2][3] == ""
    assert walls[1][2] in ("forest_green_r", "lone")
    assert walls[0][2] in ("forest_green_r", "lone")
    assert not cut_trees(walls)


def test_a_door_clears_only_the_side_it_leads_out_of():
    # Above the door, the void runs into the wall: a hole, which stays forest.
    walls = forest_walls(["#####", "~...#", "+...#", "#####"])
    assert walls[1][0] != ""
    # A door whose only way out runs into the map again clears nothing.
    walls = forest_walls(["#####", "#~~~#", "#.+.#", "#...#", "#####"])
    assert walls[1][2] != ""


@pytest.mark.parametrize("seed", range(1, 4))
def test_a_forest_door_repacks_only_the_blocks_it_touches(seed, make_spec):
    """Trees beyond the forest blocks that hold the door, its clearing, and the cells around
    the door keep their pieces."""
    spec = make_spec(kit="town", width=24, height=16, shape="organic", boundary="forest")
    game_map = generate(spec, Random(seed))
    before = draw(game_map, "town").walls
    for y, row in enumerate(game_map.tiles):
        for x, tile in enumerate(row):
            if tile != Tile.WALL:
                continue
            tiles = [list(r) for r in game_map.tiles]
            tiles[y][x] = Tile.DOOR
            after = draw(game_map.model_copy(update={"tiles": tiles}), "town").walls
            changed = {
                (cx, cy)
                for cy, r in enumerate(after)
                for cx, t in enumerate(r)
                if t != before[cy][cx]
            }
            cleared = {(cx, cy) for cx, cy in changed if after[cy][cx] is None}
            near = {(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            touched = {(cx // FOREST_BLOCK, cy // FOREST_BLOCK) for cx, cy in cleared | near}
            assert all((cx // FOREST_BLOCK, cy // FOREST_BLOCK) in touched for cx, cy in changed)


def test_forest_gives_a_ragged_edge_of_lone_trees():
    rows = ["~" * 20, "~" + "#" * 18 + "~", *["~#" + "." * 16 + "#~"] * 10, "~" + "#" * 18 + "~"]
    walls = forest_walls(rows)
    assert any(name == "lone" for row in walls for name in row)


def test_kits_without_forest_pieces_draw_walls_for_a_forest_boundary():
    tiles = (
        [[Tile.WALL] * 4] + [[Tile.WALL, Tile.FLOOR, Tile.FLOOR, Tile.WALL]] * 2 + [[Tile.WALL] * 4]
    )
    game_map = GameMap(width=4, height=4, tiles=tiles)
    assert draw(game_map.model_copy(update={"boundary": "forest"}), "dungeon") == draw(
        game_map, "dungeon"
    )


# A plus-shaped room: its outline turns inward at four inner corners, at (3, 2), (6, 2), (3, 5)
# and (6, 5), each with the outside at one diagonal only.
PLUS = [
    "   ####   ",
    "   #..#   ",
    "####..####",
    "#........#",
    "#........#",
    "####..####",
    "   #..#   ",
    "   ####   ",
]


def _plus_map() -> GameMap:
    cells = {"#": Tile.WALL, ".": Tile.FLOOR, " ": Tile.VOID}
    tiles = [[cells[c] for c in row] for row in PLUS]
    return GameMap(width=len(PLUS[0]), height=len(PLUS), tiles=tiles)


@pytest.mark.parametrize("kit", ["town", "farm"])
def test_a_fence_turning_inward_takes_the_corner_for_the_sides_it_joins(kit):
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    walls = draw(_plus_map(), kit).walls
    # The fence at (3, 2) joins the fence above and to its left, which is a bottom-right corner.
    assert walls[2][3] == ids["fence_corner_br"]
    assert walls[2][6] == ids["fence_corner_bl"]
    assert walls[5][3] == ids["fence_corner_tr"]
    assert walls[5][6] == ids["fence_corner_tl"]


@pytest.mark.parametrize(
    ("kit", "inner", "face_left", "face_right"),
    [
        (
            "dungeon",
            "stone_wall_inner_corner",
            "stone_wall_face_edge_left",
            "stone_wall_face_edge_right",
        ),
        (
            "factory",
            "metal_wall_inner_corner",
            "metal_wall_face_end_left",
            "metal_wall_face_end_right",
        ),
    ],
)
def test_a_two_row_wall_turning_inward_bends_its_rim_over_a_framed_face(
    kit, inner, face_left, face_right
):
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    drawing = draw(_plus_map(), kit)
    walls, shift = drawing.walls, drawing.shift
    assert shift == 1
    # Under the outside: the rim bends a row up, and the face below ends on the room's side.
    assert walls[2 + shift - 1][3] == ids[f"{inner}_br"]
    assert walls[2 + shift][3] == ids[face_right]
    assert walls[2 + shift - 1][6] == ids[f"{inner}_bl"]
    assert walls[2 + shift][6] == ids[face_left]
    # Over the outside: one tile, on the cell's own row.
    assert walls[5 + shift][3] == ids[f"{inner}_tr"]
    assert walls[5 + shift][6] == ids[f"{inner}_tl"]


def test_an_inner_corner_under_painted_floor_draws_no_wall_over_it():
    game_map = _plus_map()
    game_map.tiles[1][3] = Tile.FLOOR
    drawing = draw(game_map, "dungeon")
    assert drawing.walls[1 + drawing.shift][3] is None


def test_forest_tiles_block_in_the_export():
    blocking = set(load_tileset().blocking_tiles("town"))
    kit = load_tileset().kits["town"]
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    assert {ids[name] for name in kit.forest.values()} <= blocking


def test_forest_town_matches_golden(make_spec):
    spec = make_spec(kit="town", width=24, height=18, shape="organic", boundary="forest", doors=2)
    drawing = draw(generate(spec, Random(7)), "town")
    assert hashlib.sha256(drawing.model_dump_json(exclude={"scenery"}).encode()).hexdigest() == (
        "9a9aeb37708b269dcf56a963994d1303fcfa6852c3edc0a125917464dc0e3711"
    )


def _house_map() -> GameMap:
    from app.models import Building

    tiles = [[Tile.FLOOR] * 7 for _ in range(5)]
    house = Building(x=1, y=1, width=5, height=3, door=2)
    return GameMap(width=7, height=5, tiles=tiles, buildings=[house])


def test_a_house_draws_its_roof_over_a_front_with_its_door_and_windows():
    tileset = load_tileset()
    names = {e.id: e.name for e in tileset.catalog.entries if e.name.startswith("house_")}
    drawing = draw(_house_map(), "town")
    rows = [[names.get(t) for t in row[1:6]] for row in drawing.walls[drawing.shift + 1 :][:3]]
    top = rows[0]
    assert top.count("house_roof_vent") == 1 and top[0] == "house_roof_l"
    assert top[4] == "house_roof_r"
    assert rows[1] == ["house_eave_l", "house_eave", "house_eave", "house_eave", "house_eave_r"]
    assert rows[2] == [
        "house_wall_l",
        "house_window",
        "house_door",
        "house_window",
        "house_wall_r",
    ]
    assert draw(_house_map(), "town") == drawing


def test_kits_without_house_pieces_draw_a_house_as_wall_with_an_open_door():
    tileset = load_tileset()
    kit = tileset.kits["dungeon"]
    assert not kit.house
    ids = {e.name: e.id for e in tileset.catalog.entries}
    drawing = draw(_house_map(), "dungeon")
    front = drawing.walls[drawing.shift + 3][1:6]
    bottom = ids[kit.walls["bottom"]]
    assert front == [bottom, bottom, None, bottom, bottom]


def _farm_map(rows: list[str], crops=()) -> GameMap:
    """`=` is tilled, `.` grass."""
    tiles = [[Tile.FLOOR] * len(rows[0]) for _ in rows]
    ground = [[Ground.TILLED if c == "=" else Ground.GRASS for c in row] for row in rows]
    return GameMap(
        width=len(rows[0]), height=len(rows), tiles=tiles, ground=ground, crops=list(crops)
    )


def test_tilled_rows_take_end_and_middle_pieces():
    names = {e.id: e.name for e in load_tileset().catalog.entries}
    rows = [".=.....", ".=.===.", ".=.....", ".....=."]
    drawing = draw(_farm_map(rows), "farm")
    floor = [[names[t] for t in row] for row in drawing.floor]
    assert [floor[y][1] for y in range(3)] == ["tilled_dry_t", "tilled_dry_v", "tilled_dry_b"]
    assert floor[1][3:6] == ["tilled_dry_l", "tilled_dry_h", "tilled_dry_r"]
    assert floor[3][5] == "tilled_soil_single"


def test_crops_draw_their_stage_on_the_decor_layer():
    from app.models import Crop

    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    crops = [Crop(plant="corn", stage=1, x=1, y=0), Crop(plant="wheat", stage=3, x=1, y=1)]
    drawing = draw(_farm_map([".=.", ".=."], crops), "farm")
    assert drawing.decor[0][1] == ids["corn_crop_stage1"]
    assert drawing.decor[1][1] == ids["wheat_crop_stage3"]
    assert sum(t is not None for row in drawing.decor for t in row) == 2


def test_kits_without_farm_pieces_draw_tilled_as_dirt_and_skip_crops():
    from app.models import Crop

    kit = load_tileset().kits["dungeon"]
    assert not kit.tilled and not kit.crops
    drawing = draw(_farm_map(["=."], [Crop(plant="corn", stage=2, x=0, y=0)]), "dungeon")
    assert all(t is None for row in drawing.decor for t in row)


def test_a_wall_painted_over_a_crop_hides_it():
    from app.models import Crop

    game_map = _farm_map([".=."], [Crop(plant="corn", stage=2, x=1, y=0)])
    game_map.tiles[0][1] = Tile.WALL
    assert all(t is None for row in draw(game_map, "farm").decor for t in row)


def test_a_door_painted_over_a_crop_leaves_it_showing():
    from app.models import Crop

    game_map = _farm_map(["...", ".=.", "..."], [Crop(plant="corn", stage=2, x=1, y=1)])
    game_map.tiles[1][1] = Tile.DOOR
    assert draw(game_map, "farm").decor[1][1] is not None


def _pen_map() -> GameMap:
    from app.models import Animal, Building

    tiles = [[Tile.FLOOR] * 8 for _ in range(6)]
    animals = [Animal(kind="sheep", dx=1, dy=1), Animal(kind="cow", dx=4, dy=2)]
    pen = Building(kind="pen", x=1, y=1, width=6, height=4, door=3, animals=animals)
    return GameMap(width=8, height=6, tiles=tiles, buildings=[pen])


def test_a_pen_draws_a_fence_with_posts_by_its_gate_and_animals_in_its_yard():
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    drawing = draw(_pen_map(), "farm")
    rows = [row[1:7] for row in drawing.walls[drawing.shift + 1 :][:4]]

    def named(*names):
        return [ids[n] if n else None for n in names]

    assert rows[0] == named("fence_corner_tl", *["fence_top"] * 4, "fence_corner_tr")
    assert rows[1] == rows[2] == named("fence_left", None, None, None, None, "fence_right")
    assert rows[3] == named(
        "fence_corner_bl",
        "fence_horizontal",
        "fence_end_right",
        None,
        "fence_end_left",
        "fence_corner_br",
    )
    animals = {
        (x, y - drawing.shift): t
        for y, row in enumerate(drawing.decor)
        for x, t in enumerate(row)
        if t is not None
    }
    assert animals == {(2, 2): ids["sheep"], (5, 3): ids["cow"]}


def test_a_pen_skips_an_animal_on_a_cell_painted_to_void():
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    game_map = _pen_map()
    game_map.tiles[2][2] = Tile.VOID
    drawing = draw(game_map, "farm")
    animals = {
        (x, y - drawing.shift): t
        for y, row in enumerate(drawing.decor)
        for x, t in enumerate(row)
        if t is not None
    }
    assert animals == {(5, 3): ids["cow"]}


def test_kits_without_gate_posts_or_animals_draw_a_plain_fence_and_skip_animals():
    kit = load_tileset().kits["dungeon"]
    assert not kit.gate_posts and not kit.animals
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    drawing = draw(_pen_map(), "dungeon")
    bottom = ids[kit.walls["bottom"]]
    assert drawing.walls[drawing.shift + 4][2:6] == [bottom, bottom, None, bottom]
    # The dungeon's top wall is two cells tall, too tall for a fence's top row.
    assert drawing.walls[drawing.shift + 1][2:6] == [bottom] * 4
    assert all(t is None for row in drawing.decor for t in row)


def test_decor_draws_on_the_scenery_layer_where_it_shows():
    from app.models import Decor, MapObject

    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    tiles = [[Tile.FLOOR] * 4 for _ in range(2)]
    tiles[1][2] = Tile.WALL
    decor = [
        Decor(kind="sunflower", x=0, y=0),
        Decor(kind="tree", x=1, y=0),
        Decor(kind="boulder", x=2, y=1),  # Under a wall.
        Decor(kind="rocks", x=3, y=1),  # Under an object.
    ]
    game_map = GameMap(
        width=4, height=2, tiles=tiles, decor=decor, objects=[MapObject(kind="key", x=3, y=1)]
    )
    scenery = draw(game_map, "farm").scenery
    assert scenery == [[ids["sunflower"], ids["tree_small_green"], None, None], [None] * 4]
    assert all(t is None for row in draw(game_map, "dungeon").scenery for t in row)


def test_a_prop_draws_every_part_of_its_tile_from_its_top_left_cell():
    from app.models import Decor, Prop

    ids = {e.name: e for e in load_tileset().catalog.entries}
    tiles = [[Tile.FLOOR] * 5 for _ in range(3)]
    props = [Prop(kind="work_table", x=1, y=0), Prop(kind="work_table", x=3, y=2)]
    decor_map = GameMap(width=5, height=3, tiles=tiles, props=props)
    table = ids["work_table_long"].parts
    scenery = draw(decor_map, "factory").scenery
    shift = draw(decor_map, "factory").shift
    assert scenery[shift][1:4] == table
    assert scenery[2 + shift][3:5] == table[:2]  # Clipped at the map's edge.
    # A grave is two cells tall: its parts go down from its top cell.
    graves = GameMap(width=5, height=3, tiles=tiles, props=[Prop(kind="grave", x=2, y=1)])
    drawing = draw(graves, "dungeon")
    column = [row[2] for row in drawing.scenery[1 + drawing.shift :]]
    assert column == ids["grave_cross"].parts
    # A kit with no tile for a prop draws nothing for it, and it covers only its own cell,
    # where it hides decor.
    farm = graves.model_copy(
        update={"decor": [Decor(kind="sunflower", x=2, y=1), Decor(kind="weeds", x=2, y=2)]}
    )
    scenery = draw(farm, "farm").scenery
    shift = draw(farm, "farm").shift
    assert [row[2] for row in scenery[1 + shift :]] == [None, ids["weeds"].id]


def test_decor_hides_under_every_cell_of_a_prop():
    from app.models import Decor, Prop
    from app.walkable import shown_decor

    tiles = [[Tile.FLOOR] * 3 for _ in range(3)]
    decor = [Decor(kind="weeds", x=1, y=y) for y in range(3)]
    game_map = GameMap(
        width=3, height=3, tiles=tiles, decor=decor, props=[Prop(kind="grave", x=1, y=0)]
    )
    assert shown_decor(game_map, {"grave": (1, 2)}) == [decor[2]]
    assert shown_decor(game_map, {}) == decor[1:]
