import hashlib
from random import Random

import pytest

from app.drawing import _wall_piece, draw
from app.generator import generate
from app.kits import read_kits
from app.models import GameMap, Ground, MapObject, Tile
from app.spec import ObjectKind
from app.tileset import load_tileset

# Golden drawings of generated maps, one per kit and size. Update only on an intended change to
# how maps are drawn.
GOLDEN: dict[tuple[str, int, int], str] = {
    ("dungeon", 8, 6): "f7a48bc11ba2595793b19edfc78312817e6dbe34baaecb0fa4b74c550a9dd876",
    ("dungeon", 16, 12): "75f84027d87d2ecfd497e6f22e9a5d2070656c62c3724d928bbe18d765aed41c",
    ("dungeon", 5, 9): "97fa10a0dc35c1441d5305be39b2c5070799a860581788bf0f2f2b0b9ad64c43",
    ("factory", 8, 6): "ffb54f42f1534c14b4d516d6a116b2c2ffa3dff15537f4bb56a63d0c951ecf97",
    ("factory", 16, 12): "dedb74243d756f39fc8980c782219bf4ff36d892cb99480b1ec75ec684e5d7c2",
    ("factory", 5, 9): "002a4b3dfbfd74cbf16794bb5e794502c74e8058741354b5ba9b901860bf6ef3",
    ("farm", 8, 6): "8bf9f9c8c5e277e6bb73ad36828b1787538d573a6ff8bca6dce368c94ae720e8",
    ("farm", 16, 12): "b80bd90b6f0dcb323675f5b8d466c20fce4d30ec9e40831b1cae18e2a686ad79",
    ("farm", 5, 9): "aff643a4f302febdc0d329e2100a868494815b33ddf45dcbf10a0249774ba4b5",
    ("town", 8, 6): "75d96622b19206506bf8e79dfafa2401ac379049a0f7d0a4777d7dd55e4c03ca",
    ("town", 16, 12): "211160187add6618fcb3c9eb422ff06454160f5f09a07cd0f86af19a44f6f5ed",
    ("town", 5, 9): "92d309507bdb5a041a023f3601b11a895b6abbccf490a89c56a20d3807cca95f",
}


def digest(kit: str, width: int, height: int, make_spec, edits: bool = False) -> str:
    kit_objects = load_tileset().kits[kit].objects
    objects = [
        {"kind": "player_spawn", "count": 1},
        {"kind": "chest", "count": 2},
        {"kind": "key", "count": 1},
        *([{"kind": "enemy", "count": 2}] if ObjectKind.ENEMY in kit_objects else []),
        *([{"kind": "npc", "count": 1}] if ObjectKind.NPC in kit_objects else []),
    ]
    spec = make_spec(
        kit=kit,
        width=width,
        height=height,
        doors=4,
        objects=objects,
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
    "dungeon": "68c0cd3fecd4397b1ebcfab6bd3fcd483ede9bb1599ab0882cd4953c4df2236c",
    "factory": "d6bb5dc58e8cd3a1352b2468710c46ec52314f1d3b616c00854dcf41706de636",
    "farm": "35b33264df586a6b5f4e731daa44dff5e6a0e0414ee6f643612e16744c061402",
    "town": "04f3fc693f33962a89d155f25e5f9ca5248539bdea4b765a260766cb87ba74b9",
}


def test_object_variants_pick_deterministically_across_cells():
    tileset = load_tileset()
    ids = {e.name: e.id for e in tileset.catalog.entries}
    expected = {ids[name] for name in tileset.kits["dungeon"].objects[ObjectKind.ENEMY]}
    tiles = [[Tile.FLOOR] * 8 for _ in range(4)]
    enemies = [MapObject(kind="enemy", x=x, y=y) for y in range(1, 3) for x in range(1, 7)]
    game_map = GameMap(width=8, height=4, tiles=tiles, objects=enemies)
    first = [o.tile for o in draw(game_map, "dungeon").objects]
    second = [o.tile for o in draw(game_map, "dungeon").objects]
    assert first == second
    assert set(first) <= expected and len(set(first)) > 1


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


@pytest.mark.parametrize("kit", ["town", "farm"])
def test_paving_draws_as_the_kits_paving_and_dirt_beside_it_gets_an_edge(kit):
    ground = [[Ground.PAVED, Ground.DIRT, Ground.DIRT]] * 3
    tiles = [[Tile.FLOOR] * 3 for _ in range(3)]
    game_map = GameMap(width=3, height=3, tiles=tiles, ground=ground)
    names = {e.id: e.name for e in load_tileset().catalog.entries}
    drawing = draw(game_map, kit)
    floor = [[names[t] for t in row] for row in drawing.floor[drawing.shift :]]
    assert {row[0] for row in floor} == {load_tileset().kits[kit].paving}
    assert floor[1][1] == "dirt_patch_l"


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


def test_kits_need_every_forest_piece_or_none():
    from app.tileset import ThemeKit

    town = load_tileset().kits["town"].model_dump()
    with pytest.raises(ValueError, match="forest piece"):
        ThemeKit.model_validate({**town, "forest": {"top": "tree_small_green"}})


FOREST_KITS = [name for name, kit in load_tileset().kits.items() if kit.forest]


@pytest.mark.parametrize("kit_name", FOREST_KITS)
@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(1, 5))
def test_a_forest_draws_its_pieces_by_the_wall_rules(kit_name, shape, seed, make_spec):
    """Each wall cell takes the forest's piece the wall rules pick for it, and nothing else is
    on the walls layer: a door is a gap, where the floor shows."""
    spec = make_spec(kit=kit_name, width=24, height=16, shape=shape, boundary="forest", doors=2)
    game_map = generate(spec, Random(seed))
    assert not game_map.buildings
    drawing = draw(game_map, kit_name)
    kit = load_tileset().kits[kit_name]
    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    tiles, shift = game_map.tiles, drawing.shift
    for y, row in enumerate(tiles):
        for x, tile in enumerate(row):
            piece = _wall_piece(tiles, x, y) or "bottom"
            want = ids[kit.forest[piece]] if tile == Tile.WALL else None
            assert drawing.walls[y + shift][x] == want, (x, y)
            if tile == Tile.DOOR:
                assert drawing.floor[y + shift][x] is not None, (x, y)


def test_forest_draws_trees_only_on_the_walls_and_nothing_on_the_void():
    """As with walls, the void outside the outline draws nothing, and only wall cells grow
    trees, over the ground."""
    rows = ["~~~~~", "~###~", "~#.#~", "~###~", "~~~~~"]
    tiles = [[{"~": Tile.VOID, "#": Tile.WALL, ".": Tile.FLOOR}[c] for c in r] for r in rows]
    game_map = GameMap(width=5, height=5, tiles=tiles, boundary="forest")
    drawing = draw(game_map, "town")
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            assert (drawing.floor[y + drawing.shift][x] is None) == (c == "~"), (x, y)
            assert (drawing.walls[y + drawing.shift][x] is not None) == (c == "#"), (x, y)


def test_a_forest_door_is_a_gap_in_the_trees():
    rows = ["~~~~~~~", "~##+##~", "~#...#~", "~#####~"]
    codes = {".": Tile.FLOOR, "#": Tile.WALL, "+": Tile.DOOR, "~": Tile.VOID}
    tiles = [[codes[c] for c in row] for row in rows]
    drawing = draw(GameMap(width=7, height=4, tiles=tiles, boundary="forest"), "town")
    row = drawing.walls[1 + drawing.shift]
    assert [t is not None for t in row] == [False, True, True, False, True, True, False]
    assert drawing.floor[1 + drawing.shift][3] is not None


def test_a_pen_on_a_forest_map_keeps_the_kits_fence():
    from app.models import Building

    tiles = [[Tile.FLOOR] * 7 for _ in range(5)]
    game_map = GameMap(
        width=7,
        height=5,
        tiles=tiles,
        buildings=[Building(kind="pen", x=1, y=1, width=5, height=3, door=2)],
    )
    walled = draw(game_map, "town")
    forest = draw(game_map.model_copy(update={"boundary": "forest"}), "town")
    for y in range(1, 4):
        for x in range(1, 6):
            assert forest.walls[y + forest.shift][x] == walled.walls[y + walled.shift][x]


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
        "f369d9cd209e6a69fd2dc6362d1a77f32e028dc837830701d69fecb5766883e1"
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
    animals = [Animal(kind="sheep", x=2, y=2), Animal(kind="cow", x=5, y=3)]
    pen = Building(kind="pen", x=1, y=1, width=6, height=4, door=3)
    return GameMap(width=8, height=6, tiles=tiles, buildings=[pen], animals=animals)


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


def test_an_animal_draws_outside_a_pen_too():
    from app.models import Animal

    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    game_map = _pen_map()
    game_map.animals = [Animal(kind="cow", x=0, y=5)]
    drawing = draw(game_map, "farm")
    assert drawing.decor[5 + drawing.shift][0] == ids["cow"]


def test_an_animal_on_a_cell_painted_to_void_is_not_drawn():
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
        Decor(kind="pine", x=1, y=0),
        Decor(kind="boulder", x=2, y=1),  # Under a wall.
        Decor(kind="rocks", x=3, y=1),  # Under an object.
    ]
    game_map = GameMap(
        width=4, height=2, tiles=tiles, decor=decor, objects=[MapObject(kind="key", x=3, y=1)]
    )
    scenery = draw(game_map, "farm").scenery
    assert scenery == [[ids["sunflower"], ids["pine_tree_small"], None, None], [None] * 4]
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


def test_decor_shows_in_a_pens_yard_and_hides_under_its_fence():
    from app.models import Decor

    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    kit = load_tileset().kits["farm"]
    game_map = _pen_map()
    game_map.decor = [
        Decor(kind="rocks", x=3, y=2),
        Decor(kind="rocks", x=1, y=1),
        Decor(kind="rocks", x=2, y=2),  # Under the sheep, which hides it.
    ]
    drawing = draw(game_map, "farm")
    assert drawing.scenery[2 + drawing.shift][3] == ids[kit.decor["rocks"]]
    assert drawing.scenery[1 + drawing.shift][1] is None
    assert drawing.scenery[2 + drawing.shift][2] is None


def test_object_variant_stays_stable_when_moved_and_falls_back_across_kits():
    from app.drawing import placeables
    from app.models import MapObject

    ids = {e.name: e.id for e in load_tileset().catalog.entries}
    tiles = [[Tile.FLOOR] * 6 for _ in range(6)]
    at_start = GameMap(
        width=6,
        height=6,
        tiles=tiles,
        objects=[MapObject(kind="enemy", x=1, y=1, variant="cyclops")],
    )
    moved = GameMap(
        width=6,
        height=6,
        tiles=tiles,
        objects=[MapObject(kind="enemy", x=4, y=3, variant="cyclops")],
    )
    assert draw(at_start, "dungeon").objects[0].tile == ids["cyclops"]
    assert draw(moved, "dungeon").objects[0].tile == ids["cyclops"]

    # Unknown variant in another kit falls back cleanly to one of that kit's tiles for the kind.
    farm_enemies = {ids[name] for name in load_tileset().kits["farm"].objects[ObjectKind.ENEMY]}
    assert draw(moved, "farm").objects[0].tile in farm_enemies

    # Multi-variant object kinds split into one placeable per variant; single-variant kinds do not.
    dungeon_objects = [p for p in placeables("dungeon") if p.layer == "object"]
    enemy_variants = [p.variant for p in dungeon_objects if p.kind == "enemy"]
    assert enemy_variants == load_tileset().kits["dungeon"].objects[ObjectKind.ENEMY]
    npc_variants = [p.variant for p in dungeon_objects if p.kind == "npc"]
    assert npc_variants == load_tileset().kits["dungeon"].objects[ObjectKind.NPC]
    assert [p.variant for p in dungeon_objects if p.kind == "chest"] == [None]

    town_objects = [p for p in placeables("town") if p.layer == "object"]
    assert [p.variant for p in town_objects if p.kind == "enemy"] == [None]
    assert [p.variant for p in town_objects if p.kind == "npc"] == (
        load_tileset().kits["town"].objects[ObjectKind.NPC]
    )
