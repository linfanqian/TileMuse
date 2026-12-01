import hashlib
from random import Random

import pytest

from app.drawing import draw
from app.generator import generate
from app.kits import read_kits
from app.models import GameMap, Tile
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
    ("farm", 8, 6): "6969ef9191e6949dc485720c5cccaf7e26dff072b52238681de0f366ef1fcaaf",
    ("farm", 16, 12): "b1956bf027ade3c5b2a88e2f1d73624aa96f26d78c3be438ce800ea6cda60b01",
    ("farm", 5, 9): "c7dd3b37c1eb8fe361b65788fc727bc44ae06fbb654033e633d252d7a9cd562a",
    ("town", 8, 6): "012ec7a0089fb185b01ffe15220064b57eb167ee0a72af9f02941e146cd66a33",
    ("town", 16, 12): "4432d0e2d7dd27bc37b637475e2d66c07e16c274c43b42b249d03604c0e9ad65",
    ("town", 5, 9): "f69e42f378365a724ec309e79207b5343e3751404f4e8b1bbd15540d797cadfd",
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
    "farm": "fb8544837633356c925bc927b646cb4580ebacfab31301c1a150d26eeb3ce01f",
    "town": "dc4d88d95528bea76976296094775931a9fbb5a70a6140c8a6c3c2f000079295",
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
