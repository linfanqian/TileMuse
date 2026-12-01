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
