import hashlib
from random import Random

import pytest

from app.drawing import draw
from app.generator import generate
from app.kits import read_kits
from app.models import GameMap, Ground, Tile
from app.tileset import load_tileset

# Golden drawings of generated maps, one per kit and size. Update only on an intended change to
# how maps are drawn.
GOLDEN: dict[tuple[str, int, int], str] = {
    ("dungeon", 8, 6): "d690f7bc3ec2e6abd911122c78570a43e854fcfee9b432bb374d85750c738042",
    ("dungeon", 16, 12): "547c3bc324c3e27dbc235a3a77d4c9aa4bb1de66b96525f0858f5ea322308fef",
    ("dungeon", 5, 9): "8f49af72be6c3b5d1bdac968828ef8f6de1bbf4c08d2395c76d6f88cd2503f37",
    ("factory", 8, 6): "2ec8611e851b82a446b6f3e40684462371074f1113bc1b3450ba14d2f2f405f3",
    ("factory", 16, 12): "3aa967b1f85648d3027b3cc152b12578e0a9c8eb2bdc06f68076b42326292987",
    ("factory", 5, 9): "fef68a7773af1884dd427f02a9e88d6d76e06430914b15350345a2692a073b9d",
    ("farm", 8, 6): "dfcec79e5a3708e229e6a9216a1bf4c979a9202af8ff48c8e9107a19165aece0",
    ("farm", 16, 12): "4d04220c1ca9347fb5e04c67fd770328102ae8c5f5f2086829bb0011b968ba30",
    ("farm", 5, 9): "ecbec1075399ddd787c3dfc3d485d3d2537439dc23700dff634dc41221fc63d7",
    ("town", 8, 6): "21420a04f9c702c00e416d76a9d2f0f49a0986ef257fd9946a1c3e4bef2caf84",
    ("town", 16, 12): "dca21d5f72a6013a2b2bfdb533be43ba8ecd24e235043f7e2c844195fe22ede7",
    ("town", 5, 9): "410bba71c5137458e1713603dba7b57f1b465e4d732ccb6953a65c3e7d6f2257",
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
    return hashlib.sha256(drawing.model_dump_json().encode()).hexdigest()


@pytest.mark.parametrize("kit", sorted(read_kits()))
@pytest.mark.parametrize("size", [(8, 6), (16, 12), (5, 9)])
def test_drawing_matches_golden(kit, size, make_spec):
    assert digest(kit, *size, make_spec) == GOLDEN[(kit, *size)]


EDITED_GOLDEN: dict[str, str] = {
    "dungeon": "a12b379e2aee8268edad506dc841e0479160fe8c196b93898f1fa4b650bd3845",
    "factory": "56b5a93fe9b8fcd9a2fae59db199d8210f73e56b4792f5bbb41b29f3d0ac280f",
    "farm": "855046d85159bdb19e72844c026f092649dcaad3f139c6f385590ec8edff8d9d",
    "town": "ae25d2ed532c2bd8c3cf3e5d512234573b27756c05526d5e0c801a235c17552a",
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


def test_forest_masses_take_clump_pieces_facing_the_floor():
    walls = forest_walls(["~~~~~~~", "~#####~", "~#...#~", "~#...#~", "~#####~", "~~~~~~~"])
    assert walls[0][3] == "forest_green_c"  # beyond the outline: inside the mass
    # A lone tree beside a cell opens that side too, turning an edge into a corner.
    assert walls[1][3] in ("forest_green_b", "forest_green_bl", "forest_green_br", "lone")
    assert walls[2][1] in ("forest_green_r", "forest_green_tr", "forest_green_br", "lone")
    assert walls[2][5] in ("forest_green_l", "forest_green_tl", "forest_green_bl", "lone")
    assert walls[4][3] in ("forest_green_t", "forest_green_tl", "forest_green_tr", "lone")
    assert all(name == "" for row in walls[2:4] for name in row[2:5])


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
    assert walls[1][2] in ("forest_green_r", "forest_green_br", "lone")
    assert walls[0][2] == "forest_green_r"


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


def test_forest_tiles_block_in_the_export():
    blocking = set(load_tileset().blocking_tiles("town"))
    kit = load_tileset().kits["town"]
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    assert {ids[name] for name in kit.forest.values()} <= blocking


def test_forest_town_matches_golden(make_spec):
    spec = make_spec(kit="town", width=24, height=18, shape="organic", boundary="forest", doors=2)
    drawing = draw(generate(spec, Random(7)), "town")
    assert hashlib.sha256(drawing.model_dump_json().encode()).hexdigest() == (
        "812af1635fbbbfa3bacdd1cf8ee0704608c0f73b8b6510d027922af0eacdb574"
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
