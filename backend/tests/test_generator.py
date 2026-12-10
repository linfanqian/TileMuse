from collections import Counter
from random import Random

import pytest

from app.generator import _generate, _shaped, generate
from app.models import BUILDING_SIZES, GameMap, Ground, Tile
from app.spec import LayoutSpec, MaxDensityRule, Recipe, RecipeZone, density
from app.tileset import load_tileset
from app.validator import validate
from app.walkable import (
    BLOCKING_KINDS,
    Cell,
    building_walls,
    exits,
    farm_plots,
    neighbors,
    outside_sides,
    prop_cells,
    reachable,
)

SEEDS = range(40)


@pytest.fixture
def busy_spec(make_spec):
    """A spec with doors, blocking and walkable objects, and distance rules."""

    def make(**overrides):
        fields = {
            "width": 14,
            "height": 10,
            "doors": 3,
            "objects": [
                {"kind": "player_spawn", "count": 1},
                {"kind": "enemy", "count": 3},
                {"kind": "chest", "count": 4},
                {"kind": "key", "count": 1},
                {"kind": "npc", "count": 2},
            ],
            "rules": [
                {"type": "min_distance", "a": "enemy", "b": "player_spawn", "tiles": 5},
                {"type": "min_distance", "a": "enemy", "b": "enemy", "tiles": 3},
            ],
        }
        return make_spec(**{**fields, **overrides})

    return make


def doors_of(game_map: GameMap) -> list[Cell]:
    return [
        (x, y)
        for y, row in enumerate(game_map.tiles)
        for x, tile in enumerate(row)
        if tile == Tile.DOOR
    ]


def cells_of(game_map: GameMap, kind: str) -> list[Cell]:
    return [(obj.x, obj.y) for obj in game_map.objects if obj.kind == kind]


def walkable_from(game_map: GameMap, start: Cell) -> set[Cell]:
    blocked = {(obj.x, obj.y) for obj in game_map.objects if obj.kind in BLOCKING_KINDS}
    return reachable(game_map.tiles, blocked, start)


def test_same_seed_identical_map(busy_spec):
    assert generate(busy_spec(), Random(42)) == generate(busy_spec(), Random(42))


def test_different_seeds_give_different_maps(busy_spec):
    assert generate(busy_spec(), Random(1)) != generate(busy_spec(), Random(2))


def test_fixed_seed_golden_map(make_spec):
    # Golden output: catches changes across processes, machines and Python versions that
    # comparing two runs in one process cannot. Update it only on an intended generator change.
    spec = make_spec(
        width=8,
        height=6,
        doors=2,
        objects=[
            {"kind": "player_spawn", "count": 1},
            {"kind": "enemy", "count": 1},
            {"kind": "chest", "count": 2},
            {"kind": "key", "count": 1},
        ],
        rules=[{"type": "min_distance", "a": "enemy", "b": "player_spawn", "tiles": 3}],
    )
    game_map = generate(spec, Random(42))
    assert game_map.tiles == [
        [1, 1, 2, 1, 1, 1, 1, 1],
        [1, 0, 0, 0, 0, 0, 0, 1],
        [1, 0, 0, 0, 0, 0, 0, 1],
        [1, 0, 0, 0, 0, 0, 0, 2],
        [1, 0, 0, 0, 0, 0, 0, 1],
        [1, 1, 1, 1, 1, 1, 1, 1],
    ]
    assert [(o.kind, o.x, o.y) for o in game_map.objects] == [
        ("player_spawn", 1, 4),
        ("chest", 3, 3),
        ("chest", 5, 4),
        ("key", 5, 2),
        ("enemy", 4, 4),
    ]


@pytest.mark.parametrize(
    ("width", "height", "doors"), [(4, 5, 2), (5, 5, 4), (8, 8, 8), (16, 12, 3), (11, 4, 4)]
)
def test_places_exactly_the_spec_doors(make_spec, width, height, doors):
    spec = make_spec(width=width, height=height, doors=doors)
    for seed in SEEDS:
        assert len(doors_of(generate(spec, Random(seed)))) == doors


@pytest.mark.parametrize(("width", "height", "doors"), [(8, 8, 8), (20, 14, 8), (5, 8, 6)])
def test_doors_leave_room_for_their_wall_ends(make_spec, width, height, doors):
    spec = make_spec(width=width, height=height, doors=doors)
    for seed in SEEDS:
        doors_found = doors_of(generate(spec, Random(seed)))
        walls = {
            "top": [x for x, y in doors_found if y == 0],
            "bottom": [x for x, y in doors_found if y == height - 1],
            "left": [y for x, y in doors_found if x == 0],
            "right": [y for x, y in doors_found if x == width - 1],
        }
        for wall, centers in walls.items():
            length = width if wall in ("top", "bottom") else height
            assert all(2 <= center <= length - 3 for center in centers)
            ordered = sorted(centers)
            assert all(b - a >= 3 for a, b in zip(ordered, ordered[1:], strict=False))


def test_doors_can_land_on_every_wall(make_spec):
    spec = make_spec(width=20, height=14, doors=1)
    walls = set()
    for seed in SEEDS:
        ((x, y),) = doors_of(generate(spec, Random(seed)))
        walls.add("top" if y == 0 else "bottom" if y == 13 else "left" if x == 0 else "right")
    assert walls == {"top", "bottom", "left", "right"}


def test_room_is_walled_with_floor_inside(make_spec):
    game_map = generate(make_spec(width=8, height=6), Random(3))
    for y, row in enumerate(game_map.tiles):
        for x, tile in enumerate(row):
            if x in (0, 7) or y in (0, 5):
                assert tile in (Tile.WALL, Tile.DOOR)
            else:
                assert tile == Tile.FLOOR


def test_places_every_object_on_its_own_interior_cell(busy_spec):
    spec = busy_spec()
    wanted = {o.kind.value: o.count for o in spec.objects}
    for seed in SEEDS:
        game_map = generate(spec, Random(seed))
        assert Counter(obj.kind for obj in game_map.objects) == wanted
        cells = [(obj.x, obj.y) for obj in game_map.objects]
        assert len(set(cells)) == len(cells)
        assert all(0 < x < spec.width - 1 and 0 < y < spec.height - 1 for x, y in cells)


def test_every_door_stays_reachable_from_the_spawn(busy_spec):
    many_chests = [{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 20}]
    for spec in (busy_spec(), busy_spec(objects=many_chests, rules=[])):
        for seed in SEEDS:
            game_map = generate(spec, Random(seed))
            ((spawn),) = cells_of(game_map, "player_spawn")
            assert set(doors_of(game_map)) <= walkable_from(game_map, spawn)


def test_every_spawn_reaches_every_door(busy_spec):
    objects = [{"kind": "player_spawn", "count": 3}, {"kind": "chest", "count": 30}]
    for seed in SEEDS:
        game_map = generate(busy_spec(objects=objects, rules=[]), Random(seed))
        spawns = cells_of(game_map, "player_spawn")
        assert set(doors_of(game_map)) | set(spawns) <= walkable_from(game_map, spawns[0])


def test_doors_stay_connected_without_a_spawn(busy_spec):
    objects = [{"kind": "chest", "count": 40}]
    for seed in SEEDS:
        game_map = generate(busy_spec(objects=objects, rules=[]), Random(seed))
        doors = doors_of(game_map)
        x, y = doors[0]
        inside = (min(max(x, 1), 12), min(max(y, 1), 8))
        assert set(doors) <= walkable_from(game_map, inside)


def test_walkable_objects_can_be_reached(busy_spec):
    for seed in SEEDS:
        game_map = generate(busy_spec(), Random(seed))
        ((spawn),) = cells_of(game_map, "player_spawn")
        cells = {(o.x, o.y) for o in game_map.objects if o.kind not in BLOCKING_KINDS}
        assert cells <= walkable_from(game_map, spawn)


def test_keeps_min_distance_when_it_fits(busy_spec):
    for seed in SEEDS:
        game_map = generate(busy_spec(), Random(seed))
        guards = cells_of(game_map, "enemy")
        ((sx, sy),) = cells_of(game_map, "player_spawn")
        assert all(abs(x - sx) + abs(y - sy) >= 5 for x, y in guards)
        for i, (x, y) in enumerate(guards):
            assert all(abs(x - ox) + abs(y - oy) >= 3 for ox, oy in guards[i + 1 :])


def test_impossible_min_distance_still_places_every_object(make_spec):
    # The spec only rules out a pair that can't fit. Reporting the rest is the validator's job.
    spec = make_spec(
        width=8,
        height=8,
        objects=[{"kind": "enemy", "count": 6}],
        rules=[{"type": "min_distance", "a": "enemy", "b": "enemy", "tiles": 10}],
    )
    for seed in SEEDS:
        assert len(generate(spec, Random(seed)).objects) == 6


def test_full_room_places_every_object_and_keeps_the_door_reachable(make_spec):
    spec = make_spec(
        width=5,
        height=5,
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 8}],
    )
    for seed in SEEDS:
        game_map = generate(spec, Random(seed))
        assert len(game_map.objects) == 9
        ((spawn),) = cells_of(game_map, "player_spawn")
        assert set(doors_of(game_map)) <= walkable_from(game_map, spawn)


def test_impossible_rules_on_the_largest_map_still_place_every_object(make_spec):
    kinds = ["player_spawn", "chest", "key", "enemy", "npc"]
    spec = make_spec(
        width=128,
        height=128,
        doors=8,
        objects=[{"kind": kind, "count": 64} for kind in kinds],
        rules=[
            {"type": "min_distance", "a": a, "b": b, "tiles": 250}
            for i, a in enumerate(kinds)
            for b in kinds[i:]
        ],
    )
    assert len(generate(spec, Random(1)).objects) == 320


def test_tight_rooms_try_other_door_positions(make_spec):
    # A crowded room where doors far apart are hard to join around chests.
    spec = make_spec(
        width=8,
        height=8,
        doors=2,
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 12}],
    )
    for seed in SEEDS:
        game_map = generate(spec, Random(seed))
        ((spawn),) = cells_of(game_map, "player_spawn")
        assert set(doors_of(game_map)) <= walkable_from(game_map, spawn)


def test_every_chest_can_be_reached(busy_spec):
    objects = [
        {"kind": "player_spawn", "count": 1},
        {"kind": "chest", "count": 16},
        {"kind": "enemy", "count": 2},
    ]
    for seed in SEEDS:
        game_map = generate(busy_spec(objects=objects, rules=[]), Random(seed))
        ((spawn),) = cells_of(game_map, "player_spawn")
        walkable = walkable_from(game_map, spawn)
        for x, y in cells_of(game_map, "chest"):
            assert {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} & walkable


def test_walking_objects_keep_a_reachable_cell_in_a_packed_room(make_spec):
    spec = make_spec(
        width=10,
        height=10,
        objects=[
            {"kind": "player_spawn", "count": 1},
            {"kind": "chest", "count": 20},
            {"kind": "enemy", "count": 1},
            {"kind": "key", "count": 1},
        ],
    )
    for seed in SEEDS:
        game_map = generate(spec, Random(seed))
        ((spawn),) = cells_of(game_map, "player_spawn")
        cells = {(o.x, o.y) for o in game_map.objects if o.kind not in BLOCKING_KINDS}
        assert cells | set(doors_of(game_map)) <= walkable_from(game_map, spawn)


def organic_spec(make_spec, **overrides):
    fields = {
        "kit": "town",
        "width": 20,
        "height": 14,
        "shape": "organic",
        "doors": 2,
        "objects": [
            {"kind": "player_spawn", "count": 1},
            {"kind": "chest", "count": 4},
            {"kind": "enemy", "count": 2},
        ],
    }
    return make_spec(**{**fields, **overrides})


def test_fixed_seed_golden_organic_map(make_spec):
    spec = organic_spec(
        make_spec,
        width=14,
        height=10,
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 3}],
    )
    game_map = generate(spec, Random(42))
    assert game_map.tiles == [
        [3, 3, 3, 3, 3, 3, 1, 1, 1, 1, 1, 1, 1, 1],
        [3, 3, 3, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 1],
        [3, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1],
        [3, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1],
        [1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2],
        [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1],
        [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1],
        [2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 3, 3],
        [1, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 3, 3, 3],
        [1, 1, 1, 1, 1, 1, 1, 1, 1, 3, 3, 3, 3, 3],
    ]
    assert [(o.kind, o.x, o.y) for o in game_map.objects] == [
        ("player_spawn", 2, 3),
        ("chest", 2, 7),
        ("chest", 10, 6),
        ("chest", 3, 5),
    ]


def test_rect_is_the_default_shape(make_spec):
    spec = make_spec(objects=[{"kind": "player_spawn", "count": 1}])
    assert spec.shape == "rect"
    assert generate(spec, Random(1)) == generate(
        spec.model_copy(update={"shape": "rect"}), Random(1)
    )


@pytest.mark.parametrize(("width", "height", "doors"), [(12, 9, 1), (20, 14, 3), (40, 30, 4)])
@pytest.mark.parametrize("seed", range(10))
def test_organic_map_has_an_outline_and_valid_doors(make_spec, width, height, doors, seed):
    spec = organic_spec(make_spec, width=width, height=height, doors=doors)
    game_map = generate(spec, Random(seed))
    assert any(Tile.VOID in row for row in game_map.tiles)
    assert sorted(exits(game_map.tiles)) == sorted(doors_of(game_map))
    assert len(doors_of(game_map)) == doors
    for x, y in doors_of(game_map):
        top, bottom, left, right = outside_sides(game_map.tiles, (x, y))
        assert top + bottom + left + right == 1
        along = [(x - 1, y), (x + 1, y)] if top or bottom else [(x, y - 1), (x, y + 1)]
        # The door's ends are on the same straight wall as the door, not on a corner.
        assert all(game_map.tiles[b][a] == Tile.WALL for a, b in along)
        assert all(
            outside_sides(game_map.tiles, cell) == (top, bottom, left, right) for cell in along
        )
        # Nor is the wall past each end an inner corner, whose bend an end would cover.
        past = [(x - 2, y), (x + 2, y)] if top or bottom else [(x, y - 2), (x, y + 2)]
        assert all(any(outside_sides(game_map.tiles, cell)) for cell in past)
    assert validate(game_map, spec) == []


def test_organic_objects_sit_on_floor(make_spec):
    game_map = generate(organic_spec(make_spec), Random(5))
    assert all(game_map.tiles[o.y][o.x] == Tile.FLOOR for o in game_map.objects)


def test_organic_map_too_small_for_its_spec_stays_organic(make_spec):
    # A 6x6 organic outline has fewer floor cells than 16 covers; it stays organic and reports
    # the misses rather than falling back to a rectangle.
    spec = organic_spec(
        make_spec, width=6, height=6, doors=1, objects=[{"kind": "chest", "count": 16}]
    )
    game_map = generate(spec, Random(0))
    assert any(Tile.VOID in row for row in game_map.tiles)
    assert any(v.code == "missing_object" for v in validate(game_map, spec))


def test_organic_map_keeps_the_density_cap(make_spec):
    spec = organic_spec(make_spec, rules=[{"type": "max_density", "max": 0.065}])
    for seed in range(10):
        game_map = generate(spec, Random(seed))
        assert any(Tile.VOID in row for row in game_map.tiles)
        assert not [v for v in validate(game_map, spec) if v.code == "max_density"]


@pytest.mark.parametrize("seed", range(30))
def test_organic_paths_stay_on_the_floor(make_spec, seed):
    spec = organic_spec(make_spec, width=30, height=20, doors=4)
    game_map = generate(spec, Random(seed))
    assert validate(game_map, spec) == []


@pytest.mark.parametrize("seed", range(6))
def test_crowded_organic_map_keeps_every_exit_reachable(make_spec, seed):
    objects = [{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 20}]
    spec = organic_spec(make_spec, width=10, height=8, doors=2, objects=objects)
    game_map = generate(spec, Random(seed))
    assert any(Tile.VOID in row for row in game_map.tiles)
    assert not [v for v in validate(game_map, spec) if v.code.endswith("_unreachable")]


def test_organic_outline_skips_a_blob_that_fills_its_box(make_spec):
    from app.generator import _organic_outline

    # Seed 137's first 7x6 blob fills the whole box, so _organic_outline rejects it and
    # generate picks a later organic outline with void around it.
    spec = make_spec(width=7, height=6, shape="organic", doors=1, objects=[])
    assert _organic_outline(spec, Random(137)) is None
    game_map = generate(spec, Random(137))
    assert any(Tile.VOID in row for row in game_map.tiles)


def test_organic_spec_with_too_few_door_spots_places_what_fits(make_spec):
    spec = organic_spec(
        make_spec,
        width=5,
        height=5,
        doors=4,
        objects=[{"kind": "player_spawn", "count": 1}],
    )
    game_map = generate(spec, Random(0))
    assert any(Tile.VOID in row for row in game_map.tiles)
    doors = sum(row.count(Tile.DOOR) for row in game_map.tiles)
    assert 0 < doors < spec.doors
    assert [v.code for v in validate(game_map, spec)] == ["door_count"]


@pytest.mark.parametrize(
    ("kit", "width", "height", "zones", "objects"),
    [
        (
            "farm",
            20,
            14,
            [
                {"kind": "farm_plot", "count": 2},
                {"kind": "pen", "count": 1},
                {"kind": "house", "count": 1},
            ],
            [{"kind": "player_spawn", "count": 1}],
        ),
        (
            "town",
            30,
            20,
            [
                {"kind": "plaza", "count": 2},
                {"kind": "house", "count": 4},
                {"kind": "grove", "count": 2},
            ],
            [{"kind": "player_spawn", "count": 1}],
        ),
        (
            "dungeon",
            14,
            10,
            [{"kind": "shrine", "count": 1}],
            [
                {"kind": "player_spawn", "count": 1},
                {"kind": "chest", "count": 2},
                {"kind": "enemy", "count": 2},
                {"kind": "npc", "count": 2},
            ],
        ),
    ],
)
def test_organic_specs_with_zones_stay_organic(make_spec, kit, width, height, zones, objects):
    spec = make_spec(
        kit=kit,
        width=width,
        height=height,
        shape="organic",
        doors=2,
        zones=zones,
        objects=objects,
    )
    for seed in range(5):
        game_map = generate(spec, Random(seed))
        assert any(Tile.VOID in row for row in game_map.tiles)


ZONES = [
    {"kind": "house", "count": 2},
    {"kind": "farm_plot", "count": 1},
    {"kind": "plaza", "count": 1},
]


@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(8))
def test_zones_sit_on_floor_apart_and_off_the_boundary(make_spec, shape, seed):
    spec = make_spec(
        kit="town",
        width=30,
        height=20,
        shape=shape,
        doors=2,
        zones=ZONES,
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 6}],
    )
    game_map, zones = _generate(spec, Random(seed))
    assert sorted(z.kind for z in zones) == ["farm_plot", "house", "house", "plaza"]
    taken: set[tuple[int, int]] = set()
    for zone in zones:
        ring = {
            (x, y)
            for y in range(zone.y - 1, zone.y + zone.height + 1)
            for x in range(zone.x - 1, zone.x + zone.width + 1)
        }
        assert all(game_map.tiles[y][x] == Tile.FLOOR for x, y in ring)
        cells = {
            (x, y)
            for y in range(zone.y, zone.y + zone.height)
            for x in range(zone.x, zone.x + zone.width)
        }
        assert taken.isdisjoint(cells)
        taken |= ring
        assert cells.isdisjoint((o.x, o.y) for o in game_map.objects)


def test_fixed_seed_zones(make_spec):
    spec = make_spec(
        kit="town",
        width=30,
        height=20,
        shape="organic",
        doors=2,
        zones=ZONES,
        objects=[{"kind": "player_spawn", "count": 1}],
    )
    (first, zones), second = _generate(spec, Random(7)), generate(spec, Random(7))
    assert first == second
    assert [(z.kind, z.x, z.y, z.width, z.height) for z in zones] == GOLDEN_ZONES


def test_a_spec_without_zones_keeps_its_map(make_spec):
    spec = make_spec(objects=[{"kind": "player_spawn", "count": 1}])
    assert generate(spec, Random(3)) == generate(spec.model_copy(update={"zones": []}), Random(3))
    assert _generate(spec, Random(3))[1] == []


GOLDEN_ZONES = [
    ("farm_plot", 10, 5, 6, 4),
    ("house", 10, 12, 5, 4),
    ("house", 16, 10, 5, 4),
    ("plaza", 18, 4, 4, 4),
]


def test_zones_leave_a_cell_for_every_object(make_spec):
    # The organic outline holds the objects, but not the objects and the plaza together; it stays
    # organic, places every object, and reports the missing zone.
    objects = [
        {"kind": "player_spawn", "count": 1},
        {"kind": "chest", "count": 50},
        {"kind": "enemy", "count": 13},
    ]
    zones = [{"kind": "plaza", "count": 1, "width": 4, "height": 4}]
    spec = make_spec(kit="town", width=12, height=10, shape="organic", objects=objects, zones=zones)
    game_map, placed_zones = _generate(spec, Random(0))
    assert game_map == generate(spec, Random(0))
    assert any(Tile.VOID in row for row in game_map.tiles)
    assert len(game_map.objects) == 64
    assert placed_zones == []
    assert any(v.code == "missing_zone" for v in validate(game_map, spec))


@pytest.mark.parametrize("doors", [1, 2, 4])
@pytest.mark.parametrize("seed", range(10))
def test_a_zone_as_large_as_the_spec_allows_is_placed(make_spec, doors, seed):
    spec = make_spec(
        kit="farm",
        width=12,
        height=10,
        doors=doors,
        zones=[{"kind": "farm_plot", "count": 1}],
        objects=[{"kind": "player_spawn", "count": 1}],
    )
    assert [z.kind for z in _generate(spec, Random(seed))[1]] == ["farm_plot"]


def _dirt(game_map):
    return {
        (x, y)
        for y, row in enumerate(game_map.ground or [])
        for x, ground in enumerate(row)
        if ground == Ground.DIRT
    }


def _path_spec(make_spec, shape):
    return make_spec(
        kit="town",
        width=32,
        height=22,
        shape=shape,
        doors=3,
        zones=ZONES,
        objects=[
            {"kind": "player_spawn", "count": 1},
            {"kind": "chest", "count": 4},
            {"kind": "npc", "count": 2},
        ],
    )


@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(8))
def test_paths_join_every_entrance_and_zone(make_spec, shape, seed):
    game_map, zones = _generate(_path_spec(make_spec, shape), Random(seed))
    dirt = _dirt(game_map)
    start = next(iter(dirt))
    assert reachable_cells(dirt, start) == dirt  # One network.
    for x, y in dirt:  # Every cell is in a 2x2 square of dirt.
        assert any(
            all((x + dx + ox, y + dy + oy) in dirt for ox in (0, 1) for oy in (0, 1))
            for dx in (-1, 0)
            for dy in (-1, 0)
        )
    doors = [
        (x, y) for y, row in enumerate(game_map.tiles) for x, t in enumerate(row) if t == Tile.DOOR
    ]
    assert doors
    for door in doors:
        assert not dirt.isdisjoint(neighbors(door))
    for zone in zones:
        cells = _rect_cells(zone)
        if zone.kind == "house":  # The path comes to the house's door, inside its zone.
            house = next(b for b in game_map.buildings if _rect_cells(b) <= cells)
            x, y = house.door_cell()
            assert (x, y + 1) in dirt
            assert dirt.isdisjoint(_rect_cells(house))
            continue
        assert not dirt.isdisjoint({n for c in cells for n in neighbors(c)} - cells)
        assert dirt.isdisjoint(cells)
    blockers = {(o.x, o.y) for o in game_map.objects if o.kind in BLOCKING_KINDS}
    assert dirt.isdisjoint(blockers)


def _rect_cells(rect):
    return {
        (x, y)
        for y in range(rect.y, rect.y + rect.height)
        for x in range(rect.x, rect.x + rect.width)
    }


def reachable_cells(cells, start):
    seen, todo = {start}, [start]
    while todo:
        for n in neighbors(todo.pop()):
            if n in cells and n not in seen:
                seen.add(n)
                todo.append(n)
    return seen


def test_fixed_seed_paths(make_spec):
    spec = _path_spec(make_spec, "organic")
    first = generate(spec, Random(4))
    assert first == generate(spec, Random(4))
    dirt = sorted(_dirt(first))
    assert (len(dirt), dirt[0], dirt[-1]) == GOLDEN_PATH


GOLDEN_PATH = (94, (5, 3), (30, 17))


def test_a_zone_free_map_places_objects_as_before(make_spec):
    objects = [{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 5}]
    spec = make_spec(width=5, height=5, doors=1, objects=objects)
    placed = [(o.kind, o.x, o.y) for o in generate(spec, Random(11)).objects]
    assert placed == [
        ("player_spawn", 1, 2),
        ("chest", 3, 1),
        ("chest", 3, 3),
        ("chest", 2, 1),
        ("chest", 2, 3),
        ("chest", 1, 1),
    ]


def test_lay_paths_counts_a_target_it_cannot_reach():
    from app.generator import _lay_paths
    from app.models import Zone

    # Two open rooms joined only by a one-cell gap, too narrow for a two-wide path.
    rows = ["#########", "#...#...#", "#.......#", "#...#...#", "#########"]
    tiles = [[Tile.WALL if c == "#" else Tile.FLOOR for c in row] for row in rows]
    zone = Zone(kind="plaza", x=6, y=1, width=2, height=1)
    for open_row in (1, 3):
        tiles[open_row][4] = Tile.WALL
    cells, missing = _lay_paths(tiles, [(1, 2)], [zone], [None], Random(0))
    assert missing == 1
    assert all(x < 4 for x, _ in cells)


def test_walking_objects_may_stand_on_the_paths(make_spec):
    # 61 objects in the 64 cells outside the plaza: only on the paths do they all fit.
    objects = [{"kind": "player_spawn", "count": 1}, {"kind": "enemy", "count": 60}]
    zones = [{"kind": "plaza", "count": 1, "width": 4, "height": 4}]
    spec = make_spec(kit="town", width=12, height=10, doors=1, objects=objects, zones=zones)
    game_map = generate(spec, Random(0))
    assert len(game_map.objects) == 61
    assert _dirt(game_map)


def _house_spec(make_spec, shape):
    return make_spec(
        kit="town",
        width=32,
        height=22,
        shape=shape,
        doors=2,
        zones=[{"kind": "house", "count": 3}, {"kind": "plaza", "count": 1}],
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 8}],
    )


@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(6))
def test_each_house_zone_holds_a_house_whose_door_a_path_reaches(make_spec, shape, seed):
    spec = _house_spec(make_spec, shape)
    game_map, zones = _generate(spec, Random(seed))
    house_zones = [z for z in zones if z.kind == "house"]
    assert len(game_map.buildings) == len(house_zones) == 3
    dirt = _dirt(game_map)
    walls = {cell for b in game_map.buildings for cell in _rect_cells(b) if cell != b.door_cell()}
    for zone, house in zip(house_zones, game_map.buildings, strict=True):
        assert _rect_cells(house) <= _rect_cells(zone)
        (low_w, low_h), (high_w, high_h) = BUILDING_SIZES["house"]
        assert low_w <= house.width <= high_w and low_h <= house.height <= high_h
        assert 0 < house.door < house.width - 1  # Off the corners.
        x, y = house.door_cell()
        assert (x, y + 1) in dirt
    assert walls.isdisjoint((o.x, o.y) for o in game_map.objects)
    assert walls.isdisjoint(dirt)
    assert [v for v in validate(game_map, spec) if v.blocking] == []


def test_fixed_seed_houses(make_spec):
    spec = _house_spec(make_spec, "organic")
    first = generate(spec, Random(4))
    assert first == generate(spec, Random(4))
    assert [(b.x, b.y, b.width, b.height, b.door) for b in first.buildings] == GOLDEN_HOUSES


GOLDEN_HOUSES = [(23, 6, 5, 3, 3), (13, 12, 4, 3, 2), (6, 9, 5, 3, 2)]


def test_only_house_zones_get_houses(make_spec):
    spec = make_spec(kit="town", width=24, height=16, zones=[{"kind": "plaza", "count": 2}])
    assert generate(spec, Random(0)).buildings == []


def test_a_house_zone_too_small_for_a_whole_house_gets_none():
    from app.generator import _house
    from app.models import Zone

    for width, height in [(1, 1), (2, 4), (5, 3)]:
        assert _house(Zone(kind="house", x=2, y=3, width=width, height=height), Random(0)) is None
    house = _house(Zone(kind="house", x=2, y=3, width=3, height=4), Random(0))
    assert house is not None
    assert (house.x, house.y, house.width, house.height, house.door) == (2, 3, 3, 3, 1)


def _farm_spec(make_spec, shape):
    return make_spec(
        kit="farm",
        width=30,
        height=20,
        shape=shape,
        doors=2,
        zones=[{"kind": "farm_plot", "count": 2, "width": 7, "height": 5}],
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 6}],
    )


def _tilled(game_map):
    return {
        (x, y)
        for y, row in enumerate(game_map.ground or [])
        for x, ground in enumerate(row)
        if ground == Ground.TILLED
    }


@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(6))
def test_farm_plots_fill_with_rows_of_crops_with_grass_between(make_spec, shape, seed):
    spec = _farm_spec(make_spec, shape)
    game_map, zones = _generate(spec, Random(seed))
    tilled = _tilled(game_map)
    plots = [z for z in zones if z.kind == "farm_plot"]
    assert len(plots) == 2
    assert tilled == {cell for plot in plots for cell in _rect_cells(plot)} & tilled
    for plot in plots:
        cells = _rect_cells(plot) & tilled
        xs, ys = {x for x, _ in cells}, {y for _, y in cells}
        down = len(xs) < plot.width  # Rows running down skip every other column.
        lines = xs if down else ys
        assert all(
            cell in tilled for cell in _rect_cells(plot) if (cell[0] if down else cell[1]) in lines
        )
        assert all(b - a == 2 for a, b in zip(sorted(lines), sorted(lines)[1:], strict=False))
    crops = {(c.x, c.y) for c in game_map.crops}
    assert crops <= tilled
    assert len({c.stage for c in game_map.crops}) > 1
    start = next((o.x, o.y) for o in game_map.objects if o.kind == "player_spawn")
    assert tilled <= reachable(game_map.tiles, set(), start)  # Crops don't block.
    assert [v for v in validate(game_map, spec) if v.blocking] == []
    # Each plot is far enough from the other to count as its own.
    assert {frozenset(_rect_cells(p) & tilled) for p in plots} == set(
        map(frozenset, farm_plots(game_map))
    )


def test_fixed_seed_farm_plots(make_spec):
    spec = _farm_spec(make_spec, "organic")
    first = generate(spec, Random(3))
    assert first == generate(spec, Random(3))
    tilled = sorted(_tilled(first))
    crops = [(c.plant, c.stage, c.x, c.y) for c in first.crops]
    assert (len(tilled), tilled[0], tilled[-1], len(crops), crops[0]) == GOLDEN_FARM


GOLDEN_FARM = (40, (3, 8), (21, 12), 32, ("tomato", 2, 15, 8))


def test_only_farm_plots_are_tilled(make_spec):
    spec = make_spec(kit="farm", width=24, height=16, zones=[{"kind": "plaza", "count": 2}])
    game_map = generate(spec, Random(0))
    assert not _tilled(game_map) and game_map.crops == []


def test_a_plot_one_cell_thick_gets_one_row_along_it():
    from app.generator import _till
    from app.models import Zone

    for width, height in [(5, 1), (1, 5)]:
        tilled, crops = _till(
            Zone(kind="farm_plot", x=2, y=3, width=width, height=height), Random(0), "farm"
        )
        assert sorted(tilled) == sorted(
            (2 + dx, 3 + dy) for dy in range(height) for dx in range(width)
        )
        assert len({c.plant for c in crops}) <= 1


def _pen_spec(make_spec, shape):
    return make_spec(
        kit="farm",
        width=30,
        height=20,
        shape=shape,
        doors=2,
        zones=[{"kind": "pen", "count": 2}, {"kind": "house", "count": 1}],
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "chest", "count": 6}],
    )


def _fence(pen):
    return {cell for cell in _rect_cells(pen) if not pen.in_yard(*cell)} - {pen.door_cell()}


@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(6))
def test_each_pen_zone_holds_a_fenced_pen_whose_gate_a_path_reaches(make_spec, shape, seed):
    spec = _pen_spec(make_spec, shape)
    game_map, zones = _generate(spec, Random(seed))
    pen_zones = [z for z in zones if z.kind == "pen"]
    pens = [b for b in game_map.buildings if b.kind == "pen"]
    assert len(pens) == len(pen_zones) == 2
    dirt = _dirt(game_map)
    start = next((o.x, o.y) for o in game_map.objects if o.kind == "player_spawn")
    covers = {(o.x, o.y) for o in game_map.objects if o.kind in BLOCKING_KINDS}
    walkable = reachable(game_map.tiles, building_walls(game_map.buildings) | covers, start)
    for zone, pen in zip(pen_zones, pens, strict=True):
        assert _rect_cells(pen) <= _rect_cells(zone)
        (low_w, low_h), (high_w, high_h) = BUILDING_SIZES["pen"]
        assert low_w <= pen.width <= high_w and low_h <= pen.height <= high_h
        assert 0 < pen.door < pen.width - 1
        x, y = pen.door_cell()
        assert (x, y + 1) in dirt
        herd = [a for a in game_map.animals if pen.in_yard(a.x, a.y)]
        assert 1 <= len(herd) <= 4 and len({a.kind for a in herd}) == 1
        yard = {(a.x, a.y) for a in herd}
        assert yard <= walkable  # Through the gate, past the animals, which don't block.
        assert _fence(pen).isdisjoint(dirt)
        assert _fence(pen).isdisjoint((o.x, o.y) for o in game_map.objects)
    assert [v for v in validate(game_map, spec) if v.blocking] == []


def test_fixed_seed_pens(make_spec):
    spec = _pen_spec(make_spec, "organic")
    first = generate(spec, Random(2))
    assert first == generate(spec, Random(2))
    pens = [
        (
            b.x,
            b.y,
            b.width,
            b.height,
            b.door,
            [(a.kind, a.x - b.x, a.y - b.y) for a in first.animals if b.in_yard(a.x, a.y)],
        )
        for b in first.buildings
        if b.kind == "pen"
    ]
    assert pens == GOLDEN_PENS


GOLDEN_PENS = [
    (20, 5, 5, 3, 2, [("cow", 1, 1), ("cow", 2, 1)]),
    (12, 10, 5, 3, 2, [("cow", 1, 1), ("cow", 2, 1), ("cow", 3, 1)]),
]


def test_a_pen_zone_too_small_for_a_yard_gets_none():
    from app.generator import _herd, _pen
    from app.models import Zone

    for width, height in [(2, 5), (5, 3)]:
        assert (
            _pen(Zone(kind="pen", x=2, y=3, width=width, height=height), Random(0), "farm") is None
        )
    pen = _pen(Zone(kind="pen", x=2, y=3, width=3, height=4), Random(0), "farm")
    assert pen is not None
    assert (pen.kind, pen.width, pen.height, pen.door) == ("pen", 3, 3, 1)
    assert [(a.x - pen.x, a.y - pen.y) for a in _herd(pen, Random(0), "farm")] == [(1, 1)]


def _decor_spec(make_spec, shape, decor="normal", **overrides):
    return make_spec(
        **{
            "kit": "farm",
            "width": 30,
            "height": 20,
            "shape": shape,
            "boundary": "forest",
            "decor": decor,
            "doors": 2,
            "zones": [
                {"kind": "house", "count": 1},
                {"kind": "farm_plot", "count": 1},
                {"kind": "pen", "count": 1},
                {"kind": "grove", "count": 1},
                {"kind": "plaza", "count": 1},
            ],
            "objects": [
                {"kind": "player_spawn", "count": 1},
                {"kind": "chest", "count": 3},
                {"kind": "npc", "count": 2},
            ],
            **overrides,
        }
    )


@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(8))
def test_decor_keeps_off_paths_and_things_and_cuts_no_one_off(make_spec, shape, seed):
    from app.walkable import decor_blocks

    spec = _decor_spec(make_spec, shape)
    game_map, zones = _generate(spec, Random(seed))
    assert game_map.decor
    bare = {
        (x, y)
        for y, row in enumerate(game_map.ground)
        for x, g in enumerate(row)
        if g != Ground.GRASS
    }
    taken = {(o.x, o.y) for o in game_map.objects}
    taken |= {c for b in game_map.buildings for c in _cells(b)}
    cells = [(d.x, d.y) for d in game_map.decor]
    assert len(cells) == len(set(cells))
    for d in game_map.decor:
        cell = (d.x, d.y)
        assert game_map.tiles[d.y][d.x] == Tile.FLOOR
        assert cell not in bare and cell not in taken
        zone = next((z for z in zones if cell in _shaped(spec, z)), None)
        assert zone is None or zone.kind == "grove"
    blocked = {(o.x, o.y) for o in game_map.objects if o.kind in BLOCKING_KINDS}
    blocked |= building_walls(game_map.buildings)
    plain = game_map.model_copy(update={"decor": []})
    doors = [
        (x, y) for y, row in enumerate(plain.tiles) for x, t in enumerate(row) if t == Tile.DOOR
    ]
    before = {c for door in doors for c in reachable(plain.tiles, blocked, door)}
    blocking = load_tileset().blocking_decor(spec.kit)
    trees = decor_blocks(game_map, blocking, {})
    assert trees == {(d.x, d.y) for d in game_map.decor if d.kind in blocking}
    after = {c for door in doors for c in reachable(game_map.tiles, blocked | trees, door)}
    assert before - trees == after  # Every cell open before is still reachable.
    assert [v for v in validate(game_map, spec) if v.blocking] == []
    assert validate(game_map, spec) == validate(game_map.model_copy(update={"decor": []}), spec)


def _cells(area):
    return {(area.x + dx, area.y + dy) for dy in range(area.height) for dx in range(area.width)}


@pytest.mark.parametrize("seed", range(24))
def test_lush_decor_keeps_every_exit_and_object_reachable(make_spec, seed):
    # Three doors: decor that splits the map, with a door on each side, must not survive.
    spec = _decor_spec(make_spec, "organic", "lush", doors=3)
    game_map = generate(spec, Random(seed))
    assert validate(game_map, spec) == validate(game_map.model_copy(update={"decor": []}), spec)


def test_fixed_seed_decor(make_spec):
    spec = _decor_spec(make_spec, "organic")
    first = generate(spec, Random(3))
    assert first == generate(spec, Random(3))
    decor = [(d.kind, d.x, d.y) for d in first.decor]
    assert (len(decor), decor[0], decor[-1]) == GOLDEN_DECOR
    # Decor comes last, so the rest of the map is the same as without it.
    plain = generate(_decor_spec(make_spec, "organic", "none"), Random(3))
    assert first.model_copy(update={"decor": []}) == plain.model_copy(update={"decor": []})


GOLDEN_DECOR = (45, ("weeds", 14, 1), ("bush", 12, 18))


def test_density_scales_the_decor_and_none_or_a_kit_without_decor_gets_none(make_spec):
    counts = [
        sum(len(generate(_decor_spec(make_spec, "organic", d), Random(s)).decor) for s in range(4))
        for d in ("sparse", "normal", "lush")
    ]
    assert counts == sorted(counts) and counts[0] < counts[-1]
    # With none, only groves fill in.
    bare = _decor_spec(make_spec, "organic", "none")
    plain, zones = _generate(bare, Random(1))
    filled = [set(_shaped(bare, z)) for z in zones if z.kind == "grove"]
    cells = {(d.x, d.y) for d in plain.decor}
    assert len(filled) == 1 and all(zone & cells for zone in filled)
    assert cells <= set().union(*filled)
    dungeon = _decor_spec(make_spec, "organic", "lush", kit="dungeon", boundary="wall")
    assert generate(dungeon, Random(1)).decor == []


def test_decor_is_thicker_by_the_edge_than_by_the_paths(make_spec):
    near_edge = near_path = edge_cells = path_cells = 0
    for seed in range(6):
        game_map = generate(_decor_spec(make_spec, "rect", "lush"), Random(seed))
        dirt = _dirt(game_map)
        decor = {(d.x, d.y) for d in game_map.decor}
        for y, row in enumerate(game_map.tiles):
            for x, tile in enumerate(row):
                if tile != Tile.FLOOR or (x, y) in dirt:
                    continue
                if min(x, y, game_map.width - 1 - x, game_map.height - 1 - y) <= 2:
                    edge_cells += 1
                    near_edge += (x, y) in decor
                elif any((x + dx, y + dy) in dirt for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    path_cells += 1
                    near_path += (x, y) in decor
    assert near_edge / edge_cells > 2 * near_path / path_cells


@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(8))
def test_each_plaza_is_paved_around_a_well_and_pieces(make_spec, shape, seed):
    spec = _decor_spec(make_spec, shape)
    game_map, zones = _generate(spec, Random(seed))
    (plaza,) = [z for z in zones if z.kind == "plaza"]
    cells = set(_shaped(spec, plaza))
    kinds = [p.kind for p in game_map.props if (p.x, p.y) in cells]
    assert kinds.count("well") == 1 and len(kinds) >= 3
    assert {game_map.ground[y][x] for x, y in cells} == {Ground.PAVED}
    assert sum(row.count(Ground.PAVED) for row in game_map.ground) == len(cells)
    assert not [d for d in game_map.decor if (d.x, d.y) in cells]


def test_a_rounded_zone_leaves_out_its_corners_and_a_plaza_has_its_well_in_the_middle(
    make_spec,
):
    spec = _decor_spec(make_spec, "rect")
    game_map, zones = _generate(spec, Random(0))
    for zone in [z for z in zones if z.kind in ("grove", "plaza")]:
        (kept,) = [z for z in game_map.zones if z.kind == zone.kind]
        right, bottom = zone.x + zone.width - 1, zone.y + zone.height - 1
        corners = {(zone.x, zone.y), (right, zone.y), (zone.x, bottom), (right, bottom)}
        assert set(map(tuple, kept.cells)) == set(_cells(zone)) - corners
    (plaza,) = [z for z in zones if z.kind == "plaza"]
    (kept,) = [z for z in game_map.zones if z.kind == "plaza"]
    i = game_map.zones.index(kept)
    pieces = [p for p in game_map.props if p.zone == i]
    # An arranged zone keeps its pieces off the corners its shape leaves out.
    assert len(pieces) == len([p for p in game_map.props if (p.x, p.y) in _cells(plaza)])
    (mark,) = [p for p in pieces if p.kind == "well"]
    assert (mark.x, mark.y) == (plaza.x + (plaza.width - 1) // 2, plaza.y + (plaza.height - 2) // 2)


DUNGEON_AREAS = ["library", "shrine", "armory", "crypt", "mine", "vault"]
AREAS = {
    "dungeon": DUNGEON_AREAS,
    "factory": ["assembly_line", "server_room", "locker_room", "loading_dock", "storage"],
    "town": ["plaza", "archery_range"],
    "farm": ["harvest_store", "feeding_yard"],
}


def _area_spec(make_spec, shape="rect", kit="dungeon"):
    return make_spec(
        kit=kit,
        width=34,
        height=24,
        shape=shape,
        doors=2,
        zones=[{"kind": k, "count": 1} for k in AREAS[kit]],
        objects=[
            {"kind": "player_spawn", "count": 1},
            {"kind": "chest", "count": 3},
            {"kind": "key", "count": 2},
        ],
    )


def test_fixed_seed_dungeon_areas(make_spec):
    spec = _area_spec(make_spec)
    first, second = generate(spec, Random(5)), generate(spec, Random(5))
    assert first == second
    assert [(p.kind, p.x, p.y) for p in first.props] == GOLDEN_AREA_PROPS


GOLDEN_AREA_PROPS = [
    ("headstone", 19, 3),
    ("grave", 16, 2),
    ("grave", 18, 2),
    ("grave", 20, 2),
    ("grave", 22, 2),
    ("grave", 16, 5),
    ("grave", 18, 5),
    ("grave", 20, 5),
    ("grave", 22, 5),
    ("mine_cart", 12, 17),
    ("rail_top", 12, 14),
    ("rail_bottom", 12, 20),
    ("rail", 12, 16),
    ("rail", 12, 15),
    ("rail", 12, 18),
    ("rail", 12, 19),
    ("rocks", 14, 20),
    ("rubble", 13, 17),
    ("table", 26, 9),
    ("bookshelf", 24, 7),
    ("bookshelf", 25, 7),
    ("bookshelf", 26, 7),
    ("bookshelf", 27, 7),
    ("bookshelf", 28, 7),
    ("bookshelf", 29, 7),
    ("stool", 25, 9),
    ("stool", 27, 9),
    ("anvil", 6, 4),
    ("battle_axe", 4, 3),
    ("shield", 5, 3),
    ("battle_axe", 6, 3),
    ("sword", 7, 3),
    ("spear", 8, 3),
    ("sword", 9, 3),
    ("barrel", 4, 5),
    ("barrel", 8, 5),
    ("mimic", 5, 10),
    ("railing", 3, 9),
    ("railing", 6, 9),
    ("open_chest", 3, 11),
    ("blue_potion", 8, 11),
    ("blue_potion", 4, 12),
    ("well", 13, 10),
    ("spike_trap", 11, 9),
    ("spike_trap", 15, 9),
    ("spike_trap", 11, 12),
    ("spike_trap", 15, 12),
    ("blue_potion", 11, 11),
    ("red_potion", 14, 12),
]


def test_fixed_seed_factory_areas(make_spec):
    spec = _area_spec(make_spec, kit="factory")
    first, second = generate(spec, Random(5)), generate(spec, Random(5))
    assert first == second
    marks = {load_tileset().zone("factory", k).mark for k in AREAS["factory"]}
    assert [(p.kind, p.x, p.y) for p in first.props if p.kind in marks] == [
        ("crane_hook", 19, 3),
        ("conveyor", 22, 16),
        ("terminal", 15, 18),
        ("workbench", 26, 8),
        ("canister", 6, 4),
    ]
    assert len(first.props) == 39


@pytest.mark.parametrize("kit", list(AREAS))
@pytest.mark.parametrize("shape", ["rect", "organic"])
@pytest.mark.parametrize("seed", range(6))
def test_each_area_lays_out_its_mark_and_pieces_inside_it(make_spec, kit, shape, seed):
    tileset = load_tileset()
    sizes = tileset.prop_sizes(kit)
    game_map, zones = _generate(_area_spec(make_spec, shape, kit), Random(seed))
    assert sorted(z.kind for z in zones) == sorted(AREAS[kit])
    owner = {
        (z.x + dx, z.y + dy): z.kind
        for z in zones
        for dy in range(z.height)
        for dx in range(z.width)
    }
    marks = Counter()
    for prop in game_map.props:
        w, h = sizes[prop.kind]
        (kind,) = {owner.get((prop.x + dx, prop.y + dy)) for dy in range(h) for dx in range(w)}
        entry = tileset.zone(kit, kind)
        assert prop.kind in entry.kinds(), (prop, kind)
        marks[kind] += prop.kind == entry.mark
    assert marks == Counter(AREAS[kit])
    # No two pieces share a cell, and none sits on an object.
    cells = [c for p in game_map.props for c in prop_cells([p], sizes)]
    assert len(cells) == len(set(cells))
    assert not set(cells) & {(o.x, o.y) for o in game_map.objects}


@pytest.mark.parametrize("kit", list(AREAS))
@pytest.mark.parametrize("shape", ["rect", "organic"])
def test_generated_areas_pass(make_spec, kit, shape):
    spec = _area_spec(make_spec, shape, kit)
    for seed in range(10):
        assert validate(generate(spec, Random(seed)), spec) == [], seed


@pytest.mark.parametrize("kit", list(AREAS))
def test_the_map_keeps_each_arranged_zone_with_its_props(make_spec, kit):
    spec = _area_spec(make_spec, kit=kit)
    game_map = generate(spec, Random(3))
    assert game_map == generate(spec, Random(3))
    assert sorted(z.kind for z in game_map.zones) == sorted(AREAS[kit])
    tileset = load_tileset()
    sizes = tileset.prop_sizes(kit)
    for i, zone in enumerate(game_map.zones):
        props = [p for p in game_map.props if p.zone == i]
        entry = tileset.zone(kit, zone.kind)
        assert {p.kind for p in props} <= set(entry.kinds()), zone.kind
        assert prop_cells(props, sizes) <= set(zone.cells)
        mark = next(p for p in props if p.kind == entry.mark)
        assert zone.reach[0] == (mark.x, mark.y)
    assert all(p.zone is not None for p in game_map.props)
    assert all(o.zone is None for o in game_map.objects)


@pytest.mark.parametrize("seed", range(3))
def test_the_map_keeps_each_scene_zone_with_what_fills_it(make_spec, seed):
    spec = make_spec(
        kit="farm",
        width=30,
        height=24,
        decor="normal",
        zones=[{"kind": k, "count": 1} for k in ("house", "pen", "farm_plot", "grove", "plaza")],
        objects=[{"kind": "player_spawn", "count": 1}],
    )
    game_map = generate(spec, Random(seed))
    zones = {z.kind: (i, z) for i, z in enumerate(game_map.zones)}
    assert sorted(zones) == ["farm_plot", "grove", "house", "pen", "plaza"]
    for kind in ("house", "pen"):
        i, zone = zones[kind]
        (b,) = [b for b in game_map.buildings if b.zone == i]
        assert b.kind == kind
        assert set(zone.cells) == {
            (b.x + dx, b.y + dy) for dx in range(b.width) for dy in range(b.height)
        }
        assert zone.reach == []
    i, _ = zones["pen"]
    assert game_map.animals and all(a.zone == i for a in game_map.animals)
    i, plot = zones["farm_plot"]
    assert game_map.crops and all(c.zone == i for c in game_map.crops)
    assert game_map.ground[plot.reach[0][1]][plot.reach[0][0]] == Ground.TILLED
    i, grove = zones["grove"]
    assert grove.reach == []
    i, plaza = zones["plaza"]
    (mark,) = [p for p in game_map.props if p.zone == i and p.kind == "well"]
    assert plaza.reach[0] == (mark.x, mark.y)
    for d in game_map.decor:
        inside = [j for j, z in enumerate(game_map.zones) if (d.x, d.y) in z.cells]
        assert d.zone == (inside[0] if inside else None)


def test_areas_lay_out_their_pieces_where_the_kit_says(make_spec):
    from app.generator import _arrange as arrange
    from app.models import Zone

    tileset = load_tileset()
    sizes = tileset.prop_sizes("dungeon")

    def laid(kind, w, h, seed=0):
        zone = Zone(kind=kind, x=10, y=10, width=w, height=h)
        entry = tileset.zone("dungeon", kind)
        return [(p.kind, p.x - 10, p.y - 10) for p in arrange(zone, entry, sizes, Random(seed))]

    # A library's shelves line its top row, with stools either side of its table.
    library = laid("library", 6, 5)
    assert library[0] == ("table", 2, 2)
    assert [p for p in library if p[0] == "bookshelf"] == [("bookshelf", x, 0) for x in range(6)]
    assert [p for p in library if p[0] == "stool"] == [("stool", 1, 2), ("stool", 3, 2)]
    # A shrine's statues stand in its corners around the well.
    shrine = laid("shrine", 5, 4)
    assert shrine[0] == ("well", 2, 1)
    assert {p for p in shrine if p[0] == "spike_trap"} == {
        ("spike_trap", 0, 0),
        ("spike_trap", 4, 0),
        ("spike_trap", 0, 3),
        ("spike_trap", 4, 3),
    }
    # A mine's cart sits in the middle of a track that runs down it, with an end at each end.
    mine = laid("mine", 5, 7)
    assert mine[:3] == [("mine_cart", 2, 3), ("rail_top", 2, 0), ("rail_bottom", 2, 6)]
    assert sorted(y for k, x, y in mine if k == "rail" and x == 2) == [1, 2, 4, 5]
    # A crypt's graves stand in rows a cell apart, around its headstone.
    crypt = laid("crypt", 7, 5)
    assert crypt[0] == ("headstone", 3, 1)
    assert all(x % 2 == 0 and y in (0, 3) for k, x, y in crypt if k == "grave")
    # Too small a zone keeps only what fits, and one too small for its mark lays out nothing.
    assert laid("shrine", 1, 1) == []
    assert laid("shrine", 1, 2) == [("well", 0, 0)]
    assert laid("crypt", 7, 5, 3) == crypt


def _walled_room(width=7, height=5):
    tiles = [
        [
            Tile.WALL if x in (0, width - 1) or y in (0, height - 1) else Tile.FLOOR
            for x in range(width)
        ]
        for y in range(height)
    ]
    tiles[0][3] = Tile.DOOR
    return tiles


def test_no_prop_walls_in_a_blocking_object(make_spec):
    from app.generator import _furnish_zones
    from app.models import Zone

    # The chest at (1, 1) has a barrel to its right, so the vault's mimic at (1, 2) would wall
    # it in: the mimic goes.
    spec = make_spec(kit="dungeon")
    vault = [Zone(kind="vault", x=1, y=2, width=1, height=1)]
    placed = [("chest", (1, 1)), ("chest", (2, 1))]
    tiles = _walled_room()
    assert _furnish_zones(spec, Random(0), tiles, vault, placed, set(), [(3, 0)]) == []
    kept = _furnish_zones(spec, Random(0), tiles, vault, placed[:1], set(), [(3, 0)])
    assert [(p.kind, p.x, p.y) for p in kept] == [("mimic", 1, 2)]


def test_a_walled_in_mark_that_doesn_t_block_goes_too(make_spec, monkeypatch):
    from app import generator
    from app.models import Zone
    from app.tileset import ZoneEntry

    # Barrels wall in the cell a rail marks, and nothing that blocks can be taken away instead.
    tileset = load_tileset()
    kit = tileset.kits["dungeon"]
    rail = ZoneEntry(fill="arrange", size=(1, 1), about="a rail", mark="rail")
    kits = {**tileset.kits, "dungeon": kit.model_copy(update={"zones": {"mine": rail}})}
    monkeypatch.setattr(
        generator, "load_tileset", lambda: tileset.model_copy(update={"kits": kits})
    )
    mine = [Zone(kind="mine", x=3, y=2, width=1, height=1)]
    placed = [("chest", c) for c in ((2, 2), (4, 2), (3, 1), (3, 3))]
    tiles = _walled_room()
    spec = make_spec(kit="dungeon")
    furnished = generator._furnish_zones(spec, Random(0), tiles, mine, placed, set(), [(3, 0)])
    assert furnished == []


def test_areas_leave_out_pieces_past_max_density(make_spec):
    spec = _area_spec(make_spec).model_copy(
        update={"rules": [MaxDensityRule(type="max_density", max=0.05)]}
    )
    for seed in range(4):
        game_map = generate(spec, Random(seed))
        assert validate(game_map, spec) == [], seed
        marks = {load_tileset().zone("dungeon", k).mark for k in DUNGEON_AREAS}
        assert marks <= {p.kind for p in game_map.props}
        assert len(game_map.props) < len(generate(_area_spec(make_spec), Random(seed)).props)


def test_a_prop_dropped_for_density_doesn_t_bare_walled_in_floor(make_spec, monkeypatch):
    from app import generator
    from app.models import Prop, Zone
    from app.walkable import interior, reachable

    # Barrels ring one in the middle, which is laid out last, so max_density drops it first and
    # bares a cell the ring walls in: a barrel of the ring goes too.
    ring = [Prop(kind="barrel", x=x, y=y) for y in (2, 3, 4) for x in (4, 5, 6) if (x, y) != (5, 3)]
    laid = [Prop(kind="mimic", x=1, y=4), *ring, Prop(kind="barrel", x=5, y=3)]
    monkeypatch.setattr(generator, "_arrange", lambda *_: laid)
    tiles = _walled_room(9, 7)
    cap = density(len(laid) - 1, interior(tiles))
    spec = make_spec(kit="dungeon").model_copy(
        update={"rules": [MaxDensityRule(type="max_density", max=cap)]}
    )
    vault = [Zone(kind="vault", x=4, y=2, width=3, height=3)]
    props = generator._furnish_zones(spec, Random(0), tiles, vault, [], set(), [(3, 0)])
    assert ("barrel", 5, 3) not in [(p.kind, p.x, p.y) for p in props]
    blocked = {(p.x, p.y) for p in props}
    floor = {(x, y) for y, row in enumerate(tiles) for x, t in enumerate(row) if t == Tile.FLOOR}
    assert floor - blocked <= reachable(tiles, blocked, (3, 0))


def test_fixed_seed_recipe_zone():
    """A suggested zone lays out as the kit's arranged zones do, from its recipe alone."""
    recipe = Recipe(
        name="forge",
        about="a smithy",
        size=(5, 4),
        mark="anvil",
        pieces=[
            {"kinds": ["barrel"], "place": "corners"},
            {"kinds": ["sword", "spear"], "place": "scatter", "count": (1, 2)},
        ],
    )
    spec = LayoutSpec(
        theme="forge",
        mood="hot",
        kit="dungeon",
        width=16,
        height=12,
        recipes=[recipe],
        zones=[RecipeZone(kind="forge", count=1)],
    )
    game_map = generate(spec, Random(3))
    assert game_map == generate(spec, Random(3))
    (zone,) = game_map.zones
    assert (zone.kind, zone.cells[0], len(zone.cells)) == ("forge", (8, 6), 20)
    assert [(p.kind, p.x, p.y, p.zone) for p in game_map.props] == [
        ("anvil", 10, 7, 0),
        ("barrel", 8, 6, 0),
        ("barrel", 12, 6, 0),
        ("barrel", 8, 9, 0),
        ("barrel", 12, 9, 0),
        ("spear", 11, 6, 0),
    ]


def test_generator_assigns_deterministic_object_variants(make_spec):
    from app.spec import ObjectKind, ObjectRequirement

    spec = make_spec(
        kit="dungeon",
        width=12,
        height=10,
        objects=[
            ObjectRequirement(kind=ObjectKind.PLAYER_SPAWN, count=1),
            ObjectRequirement(kind=ObjectKind.CHEST, count=1),
            ObjectRequirement(kind=ObjectKind.ENEMY, count=3),
            ObjectRequirement(kind=ObjectKind.NPC, count=2),
        ],
    )
    first = generate(spec, Random(7))
    second = generate(spec, Random(7))
    assert first == second

    kit_objects = load_tileset().kits["dungeon"].objects
    for obj in first.objects:
        if obj.kind in ("enemy", "npc"):
            assert obj.variant in kit_objects[ObjectKind(obj.kind)]
        else:
            assert obj.variant is None
