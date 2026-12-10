from random import Random

import pytest

from app.explainer import FALLBACK_TEMPLATE, TEMPLATES, explain
from app.generator import generate
from app.models import Building, Decor, GameMap, Ground, MapObject, Tile
from app.validator import validate

SPAWN = ("player_spawn", 1, 1)
SPAWN_SPEC = {"kind": "player_spawn", "count": 1}


def room(
    width=8, height=6, doors=((3, 0),), objects=(SPAWN,), void=(), buildings=(), decor=(), tilled=()
):
    """A walled room with doors on the walls, objects and decor as (kind, x, y), void cells,
    buildings as (x, y, width, height, door), and tilled cells."""
    tiles = [
        [
            Tile.WALL if x in (0, width - 1) or y in (0, height - 1) else Tile.FLOOR
            for x in range(width)
        ]
        for y in range(height)
    ]
    for x, y in doors:
        tiles[y][x] = Tile.DOOR
    for x, y in void:
        tiles[y][x] = Tile.VOID
    return GameMap(
        width=width,
        height=height,
        tiles=tiles,
        objects=[MapObject(kind=kind, x=x, y=y) for kind, x, y in objects],
        ground=[
            [Ground.TILLED if (x, y) in tilled else Ground.GRASS for x in range(width)]
            for y in range(height)
        ]
        if tilled
        else None,
        decor=[Decor(kind=kind, x=x, y=y) for kind, x, y in decor],
        buildings=[
            Building(kind=kind, x=x, y=y, width=w, height=h, door=d)
            for x, y, w, h, d, *rest in buildings
            for kind in [rest[0] if rest else "house"]
        ],
    )


def codes(game_map, spec):
    return [v.code for v in validate(game_map, spec)]


def test_open_room_has_no_violations(make_spec):
    assert validate(room(), make_spec()) == []


def test_map_without_a_spawn_is_walked_from_its_doors(make_spec):
    # Cover and light close off (6, 1), the only way to the second door at (7, 1).
    doors = [(3, 0), (7, 1)]
    spec = make_spec(doors=2)
    assert validate(room(doors=doors, objects=[("guard", 2, 2)]), spec) == []

    cut = room(doors=doors, objects=[("cover", 5, 1), ("light", 6, 2), ("key", 6, 1)])
    assert [(v.code, v.x, v.y) for v in validate(cut, spec)] == [
        ("door_unreachable", 7, 1),
        ("object_unreachable", 6, 1),
    ]


def test_a_missing_spawn_is_reported_once(make_spec):
    spec = make_spec(objects=[{"kind": "player_spawn", "count": 1}])
    (violation,) = validate(room(objects=[]), spec)
    assert violation.details == {"kind": "player_spawn", "expected": 1, "found": 0}


def test_missing_object(make_spec):
    spec = make_spec(
        objects=[
            {"kind": "player_spawn", "count": 1},
            {"kind": "guard", "count": 2},
            {"kind": "key", "count": 1},
        ]
    )
    enough = room(objects=[SPAWN, ("guard", 3, 3), ("guard", 5, 3), ("key", 4, 4)])
    assert validate(enough, spec) == []

    (violation,) = validate(room(objects=[SPAWN, ("guard", 3, 3), ("key", 4, 4)]), spec)
    assert violation.code == "missing_object"
    assert violation.details == {"kind": "guard", "expected": 2, "found": 1}


def test_extra_object(make_spec):
    spec = make_spec(objects=[{"kind": "player_spawn", "count": 1}, {"kind": "guard", "count": 1}])
    # A kind the spec doesn't list is never too many.
    assert (
        validate(room(objects=[SPAWN, ("guard", 3, 3), ("key", 4, 4), ("key", 2, 4)]), spec) == []
    )

    (violation,) = validate(room(objects=[SPAWN, ("guard", 3, 3), ("guard", 5, 3)]), spec)
    assert violation.code == "extra_object"
    assert violation.details == {"kind": "guard", "expected": 1, "found": 2}
    assert not violation.blocking


def test_door_unreachable(make_spec):
    # Cover and light close off (6, 1), the only way to the door at (7, 1).
    walls_off = [SPAWN, ("cover", 5, 1), ("light", 6, 2)]
    open_side = [SPAWN, ("cover", 5, 1)]
    spec = make_spec()
    assert validate(room(doors=[(7, 1)], objects=open_side), spec) == []

    (violation,) = validate(room(doors=[(7, 1)], objects=walls_off), spec)
    assert (violation.code, violation.x, violation.y) == ("door_unreachable", 7, 1)


@pytest.mark.parametrize("kind", ["guard", "key", "player_spawn"])
def test_walking_object_unreachable(make_spec, kind):
    # Chests box in the cell (6, 1). The cover there is never reported: it blocks anyway.
    box = [("chest", 5, 1), ("chest", 6, 2)]
    assert validate(room(objects=[SPAWN, *box, ("cover", 6, 1)]), make_spec()) == []

    (violation,) = validate(room(objects=[SPAWN, *box, (kind, 6, 1)]), make_spec())
    assert (violation.code, violation.x, violation.y) == ("object_unreachable", 6, 1)
    assert violation.details == {"kind": kind}


def test_door_count(make_spec):
    assert validate(room(doors=[(3, 0), (7, 2)]), make_spec(doors=2)) == []

    for doors in ([(3, 0)], [(3, 0), (7, 2), (0, 2)]):
        (violation,) = validate(room(doors=doors), make_spec(doors=2))
        assert violation.code == "door_count"
        assert violation.details == {"expected": 2, "found": len(doors)}


@pytest.mark.parametrize("kind", ["player_spawn", "chest", "cover"])
def test_object_on_a_wall(make_spec, kind):
    assert validate(room(objects=[SPAWN, (kind, 2, 1)]), make_spec()) == []

    # Only object_on_wall is reported, even for a chest with an open side or a spawn.
    (violation,) = validate(room(objects=[SPAWN, (kind, 2, 0)]), make_spec())
    assert (violation.code, violation.x, violation.y) == ("object_on_wall", 2, 0)
    assert violation.details == {"kind": kind}


@pytest.mark.parametrize("wall", [(2, 0), (0, 2)])
def test_spawn_on_a_wall_is_reported_alone(make_spec, wall):
    # Doors and objects are judged from the next spawn, or from the door if there is none.
    stuck = ("player_spawn", *wall)
    for others in ([("player_spawn", 5, 3)], [("key", 2, 2)]):
        (violation,) = validate(room(objects=[stuck, *others]), make_spec())
        assert (violation.code, violation.x, violation.y) == ("object_on_wall", *wall)


def test_map_with_nowhere_to_start_reports_only_the_doors(make_spec):
    # No spawn and no doors: objects can't be judged, so only door_count is reported.
    objects = [("key", 2, 2), ("guard", 3, 3), ("chest", 4, 4)]
    assert codes(room(doors=[], objects=objects), make_spec()) == ["door_count"]


def test_object_off_the_map(make_spec):
    assert validate(room(objects=[SPAWN, ("key", 2, 2)], void=[(0, 0), (4, 4)]), make_spec()) == []

    # Only object_off_map is reported, even for a spawn.
    for kind in ("key", "player_spawn"):
        (violation,) = validate(room(objects=[SPAWN, (kind, 4, 4)], void=[(4, 4)]), make_spec())
        assert (violation.code, violation.x, violation.y) == ("object_off_map", 4, 4)
        assert violation.details == {"kind": kind}


def test_door_next_to_the_void_leads_out(make_spec):
    # A notch cut into the top wall: the door at its bottom leads out, the walled-in one doesn't.
    notched = room(doors=[(3, 1)], void=[(3, 0)])
    assert validate(notched, make_spec()) == []
    assert codes(room(doors=[(3, 1)]), make_spec()) == ["door_count"]


def test_void_cells_cut_off_the_room(make_spec):
    # A column of void splits the room: the key on the far side can't be reached.
    split = room(objects=[SPAWN, ("key", 5, 2)], void=[(4, y) for y in range(6)])
    assert [(v.code, v.x, v.y) for v in validate(split, make_spec())] == [
        ("object_unreachable", 5, 2)
    ]


def test_max_density_counts_only_the_tiles_inside_the_outline(make_spec):
    # 8x6 has 24 interior tiles. A void cell in the middle makes it and its 4 sides edge tiles.
    spec = make_spec(
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "cover", "count": 4}],
        rules=[{"type": "max_density", "max": 0.25}],
    )
    covers = [("cover", x, 4) for x in range(2, 6)]
    assert validate(room(objects=[SPAWN, *covers]), spec) == []
    (violation,) = validate(room(objects=[SPAWN, *covers], void=[(3, 2)]), spec)
    assert violation.code == "max_density"


def test_door_inside_the_room_does_not_count(make_spec):
    assert codes(room(doors=[(3, 3)]), make_spec()) == ["door_count"]


def test_blocked_door_is_reported_when_there_is_no_spawn(make_spec):
    objects = [("cover", 3, 0), ("key", 4, 4)]
    assert [(v.code, v.x, v.y) for v in validate(room(objects=objects), make_spec())] == [
        ("door_unreachable", 3, 0)
    ]


@pytest.mark.parametrize("doors", [[(3, 0)], [(3, 0), (7, 2)]])
def test_door_walled_off_from_the_room_is_reported_when_there_is_no_spawn(make_spec, doors):
    # A wall at (3, 1) shuts the door at (3, 0) out of the room. Starting on that door must not
    # count as reaching it.
    game_map = room(doors=doors, objects=[])
    game_map.tiles[1][3] = Tile.WALL
    spec = make_spec(doors=len(doors))
    assert validate(room(doors=doors, objects=[]), spec) == []

    (violation,) = validate(game_map, spec)
    assert (violation.code, violation.x, violation.y) == ("door_unreachable", 3, 0)


def test_spawn_on_a_blocking_object_is_reported_alone(make_spec):
    (violation,) = validate(room(objects=[SPAWN, ("cover", 1, 1), ("key", 4, 4)]), make_spec())
    assert (violation.code, violation.details) == ("object_unreachable", {"kind": "player_spawn"})


def test_boxed_in_spawn_is_reported_whatever_the_order(make_spec):
    # Covers box in the spawn at (6, 1). The spawn at (1, 1) reaches the door.
    boxed = [("player_spawn", 6, 1), ("cover", 5, 1), ("cover", 6, 2)]
    for objects in ([SPAWN, *boxed], [*boxed, SPAWN]):
        (violation,) = validate(room(objects=objects), make_spec())
        assert (violation.code, violation.x, violation.y) == ("object_unreachable", 6, 1)


def test_chest_needs_a_reachable_side(make_spec):
    # The chest at (6, 1) sits in the corner behind the cover at (5, 1) and the light at (6, 2).
    beside = room(objects=[SPAWN, ("chest", 6, 1), ("cover", 5, 1)])
    assert validate(beside, make_spec()) == []

    boxed = room(objects=[SPAWN, ("chest", 6, 1), ("cover", 5, 1), ("light", 6, 2)])
    (violation,) = validate(boxed, make_spec())
    assert (violation.code, violation.details) == ("object_unreachable", {"kind": "chest"})


def test_max_density_matches_the_spec_at_the_limit(make_spec):
    # 8x6 has 24 interior tiles. 6 objects is exactly 0.25, which the spec also allows.
    spec = make_spec(
        width=8,
        height=6,
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "cover", "count": 5}],
        rules=[{"type": "max_density", "max": 0.25}],
    )
    covers = [("cover", x, 4) for x in range(2, 7)]
    assert validate(room(objects=[SPAWN, *covers]), spec) == []

    # A key, which the spec doesn't list, so it isn't one too many.
    (violation,) = validate(room(objects=[SPAWN, *covers, ("key", 3, 2)]), spec)
    assert violation.code == "max_density"
    assert violation.details == {"objects": 7, "max": 0.25}


def test_max_density_on_a_map_with_no_interior(make_spec):
    spec = make_spec(rules=[{"type": "max_density", "max": 0.5}])
    tiny = GameMap(
        width=2, height=2, tiles=[[0, 0], [0, 0]], objects=[{"kind": "key", "x": 0, "y": 0}]
    )
    assert "max_density" in codes(tiny, spec)


@pytest.mark.parametrize(
    ("a", "b", "first", "second"),
    [("guard", "guard", "guard", "guard"), ("guard", "player_spawn", "player_spawn", "guard")],
)
def test_min_distance(make_spec, a, b, first, second):
    spec = make_spec(
        objects=[{"kind": "player_spawn", "count": 1}, {"kind": "guard", "count": 2}],
        rules=[{"type": "min_distance", "a": a, "b": b, "tiles": 4}],
    )
    # The spawn is far from both guards unless it is one of the pair.
    far_spawn = [] if "player_spawn" in (first, second) else [("player_spawn", 1, 4)]
    far_guard = [("guard", 6, 4)] if "player_spawn" in (first, second) else []
    exactly_4 = [*far_spawn, (first, 1, 1), (second, 3, 3), *far_guard]
    assert validate(room(objects=exactly_4), spec) == []

    too_close = [*far_spawn, (first, 1, 1), (second, 2, 3), *far_guard]
    (violation,) = validate(room(objects=too_close), spec)
    assert (violation.code, violation.x, violation.y) == ("min_distance", 1, 1)
    assert violation.details == {
        "kind": first,
        "other": second,
        "other_x": 2,
        "other_y": 3,
        "distance": 3,
        "tiles": 4,
    }


# A house from (4, 1) to (6, 2), with its door at (5, 2).
HOUSE = (4, 1, 3, 2, 1)


def test_a_house_with_an_open_door_passes(make_spec):
    assert validate(room(buildings=[HOUSE]), make_spec()) == []


def test_a_house_door_shut_in_by_a_cover_is_unreachable(make_spec):
    game_map = room(objects=[SPAWN, ("cover", 5, 3)], buildings=[HOUSE])
    violations = validate(game_map, make_spec())
    assert [(v.code, v.x, v.y, v.blocking) for v in violations] == [
        ("house_door_unreachable", 5, 2, True)
    ]


def test_an_object_in_a_house_wall_is_inside_a_wall(make_spec):
    spec = make_spec(objects=[SPAWN_SPEC, {"kind": "key", "count": 1}])
    assert codes(room(objects=[SPAWN, ("key", 4, 2)], buildings=[HOUSE]), spec) == [
        "object_on_wall"
    ]
    assert codes(room(objects=[SPAWN, ("key", 5, 2)], buildings=[HOUSE]), spec) == []


def test_a_house_is_a_wall_the_player_walks_around(make_spec):
    spec = make_spec(objects=[SPAWN_SPEC, {"kind": "key", "count": 1}])
    objects = [SPAWN, ("key", 6, 2)]
    assert codes(room(objects=objects, buildings=[(3, 1, 3, 3, 1)], doors=[(1, 0)]), spec) == []
    # As tall as the room, the house cuts the spawn off from the key.
    tall = room(objects=objects, buildings=[(3, 1, 3, 4, 1)], doors=[(1, 0)])
    assert "object_unreachable" in codes(tall, spec)


# A pen from (3, 1) to (6, 3), with a yard at (4, 2) to (5, 2) and its gate at (5, 3).
PEN = (3, 1, 4, 3, 2, "pen")


def test_a_pen_with_an_open_gate_passes_and_its_yard_is_reachable(make_spec):
    spec = make_spec(objects=[SPAWN_SPEC, {"kind": "key", "count": 1}])
    game_map = room(objects=[SPAWN, ("key", 4, 2)], buildings=[PEN], doors=[(1, 0)], height=6)
    assert validate(game_map, spec) == []


def test_a_pen_gate_shut_in_by_a_cover_is_unreachable(make_spec):
    game_map = room(objects=[SPAWN, ("cover", 5, 4)], buildings=[PEN], doors=[(1, 0)])
    violations = validate(game_map, make_spec())
    assert [(v.code, v.x, v.y, v.details) for v in violations] == [
        ("house_door_unreachable", 5, 3, {"kind": "pen"})
    ]


def test_an_object_on_a_pen_fence_is_inside_a_wall(make_spec):
    spec = make_spec(objects=[SPAWN_SPEC, {"kind": "key", "count": 1}])
    game_map = room(objects=[SPAWN, ("key", 3, 2)], buildings=[PEN], doors=[(1, 0)])
    assert codes(game_map, spec) == ["object_on_wall"]


# A plaza's boulder at (5, 3) with void on every side.
ISLAND_MARK = ("boulder", 5, 3)
ISLAND_MOAT = [(4, 3), (6, 3), (5, 2), (5, 4)]
ISLAND_REACH = [(5, 3), *ISLAND_MOAT]


def every_violation(make_spec):
    """Maps that between them break every rule, checked against one spec."""
    spec = make_spec(
        kit="town",
        objects=[{"kind": "player_spawn", "count": 2}, {"kind": "guard", "count": 2}],
        zones=[{"kind": "plaza", "count": 1, "width": 2, "height": 2}],
        rules=[
            {"type": "max_density", "max": 0.05},
            {"type": "min_distance", "a": "guard", "b": "guard", "tiles": 4},
        ],
    )
    broken = [
        room(objects=[]),
        room(doors=[], objects=[("key", 0, 2)]),
        room(
            doors=[(7, 1)],
            objects=[SPAWN, ("cover", 5, 1), ("light", 6, 2), ("guard", 6, 1), ("guard", 5, 2)],
        ),
        # Nowhere to start: the spawn is under a cover and the door is walled in.
        room(objects=[SPAWN, ("cover", 1, 1), ("cover", 3, 1)]),
        room(objects=[SPAWN, ("key", 2, 2)], void=[(2, 2)]),
        zoned(room(decor=[ISLAND_MARK], void=ISLAND_MOAT), ("plaza", [(5, 3)], ISLAND_REACH)),
        room(objects=[SPAWN, ("cover", 5, 3)], buildings=[HOUSE]),
        zoned(
            room(objects=[SPAWN, ("player_spawn", 2, 1), ("player_spawn", 3, 1)]),
            ("plaza", [(4, 3)], []),
            ("plaza", [(2, 3)], []),
        ),
    ]
    violations = [v for game_map in broken for v in validate(game_map, spec)]
    assert {v.code for v in violations} == set(TEMPLATES)
    return violations


def test_every_code_has_a_template_that_fills(make_spec):
    # A template naming a detail its rule doesn't set falls back instead of raising, so
    # check the text: only the fallback reads like this.
    violations = every_violation(make_spec)
    for violation, explanation in zip(violations, explain(violations), strict=True):
        assert explanation.text != FALLBACK_TEMPLATE.format(code=violation.code), violation


# Rules that make a map unplayable. The editor undoes an edit that breaks one.
HARD_CODES = {
    "missing_object",
    "object_on_wall",
    "object_off_map",
    "door_unreachable",
    "object_unreachable",
    "zone_unreachable",
    "house_door_unreachable",
}


def test_only_hard_rules_are_blocking(make_spec):
    for violation in every_violation(make_spec):
        assert violation.blocking == (violation.code in HARD_CODES), violation.code


@pytest.mark.parametrize("spawns", [2, 0])
def test_generated_maps_pass(make_spec, spawns):
    objects = [
        {"kind": "guard", "count": 3},
        {"kind": "cover", "count": 12},
        {"kind": "chest", "count": 2},
        {"kind": "key", "count": 1},
        {"kind": "light", "count": 2},
    ]
    rules = [{"type": "max_density", "max": 0.3}]
    if spawns:
        objects.append({"kind": "player_spawn", "count": spawns})
        rules.append({"type": "min_distance", "a": "guard", "b": "player_spawn", "tiles": 5})
    spec = make_spec(width=14, height=10, doors=3, objects=objects, rules=rules)
    for seed in range(40):
        assert validate(generate(spec, Random(seed)), spec) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"width": 5, "height": 5, "objects": [SPAWN_SPEC, {"kind": "cover", "count": 8}]},
        {
            "width": 8,
            "height": 8,
            "doors": 2,
            "objects": [SPAWN_SPEC, {"kind": "cover", "count": 30}],
        },
        {
            "width": 10,
            "height": 10,
            "objects": [
                SPAWN_SPEC,
                {"kind": "cover", "count": 60},
                {"kind": "chest", "count": 2},
                {"kind": "key", "count": 1},
            ],
        },
        {
            "width": 8,
            "height": 8,
            "doors": 3,
            "objects": [{"kind": "guard", "count": 6}],
            "rules": [{"type": "min_distance", "a": "guard", "b": "guard", "tiles": 10}],
        },
    ],
    ids=["full room", "tight doors", "packed", "spacing that can't hold"],
)
def test_generated_maps_keep_the_hard_rules_when_the_room_has_space(make_spec, fields):
    # Spec rules may not hold in a crowded room, but the hard rules do, so a new map starts out
    # playable. A room too full to join every door can't keep them: about 70% of the room in
    # blocking objects is too much for some layouts.
    spec = make_spec(**fields)
    for seed in range(40):
        blocking = [v for v in validate(generate(spec, Random(seed)), spec) if v.blocking]
        assert blocking == [], seed


def zoned(game_map, *zones):
    """The map with zones as (kind, cells, reach)."""
    from app.models import MapZone

    kept = [MapZone(kind=k, cells=cells, reach=reach) for k, cells, reach in zones]
    return game_map.model_copy(update={"zones": kept})


def test_missing_zone_counts_the_zones_the_map_keeps(make_spec):
    spec = make_spec(zones=[{"kind": "house", "count": 2, "width": 2, "height": 2}])
    houses = room(buildings=[(1, 2, 2, 2, 0), (4, 2, 2, 2, 0)])
    lot = [(1, 2), (2, 2), (1, 3), (2, 3)]
    other = [(4, 2), (5, 2), (4, 3), (5, 3)]
    # Buildings alone, out of any zone, stand for none.
    assert [(v.code, v.details) for v in validate(houses, spec)] == [
        ("missing_zone", {"kind": "house", "expected": 2, "found": 0})
    ]
    one = zoned(houses, ("house", lot, []))
    assert [(v.code, v.details) for v in validate(one, spec)] == [
        ("missing_zone", {"kind": "house", "expected": 2, "found": 1})
    ]
    assert codes(zoned(houses, ("house", lot, []), ("pen", other, [])), spec) == ["missing_zone"]
    assert validate(zoned(houses, ("house", lot, []), ("house", other, [])), spec) == []


def test_a_loose_mark_is_no_zone(make_spec):
    from app.models import Prop

    spec = make_spec(kit="town", zones=[{"kind": "plaza", "count": 1, "width": 2, "height": 2}])
    sign = room().model_copy(update={"props": [Prop(kind="signpost", x=4, y=3)]})
    assert codes(sign, spec) == ["missing_zone"]
    spec = make_spec(kit="dungeon", zones=[{"kind": "crypt", "count": 1, "width": 2, "height": 2}])
    marked = room().model_copy(update={"props": [Prop(kind="headstone", x=4, y=2)]})
    assert codes(marked, spec) == ["missing_zone"]
    assert validate(zoned(marked, ("crypt", [(4, 2)], [(4, 2), (4, 1)])), spec) == []


def test_zones_sharing_a_mark_count_once_each(make_spec):
    from app.models import Prop

    spec = make_spec(
        kit="dungeon",
        zones=[
            {"kind": "shrine", "count": 1, "width": 2, "height": 2},
            {"kind": "well_yard", "count": 1, "width": 2, "height": 2},
        ],
    )
    well = room().model_copy(update={"props": [Prop(kind="well", x=4, y=2, zone=0)]})
    shrine = zoned(well, ("shrine", [(4, 2)], [(4, 2), (4, 1)]))
    assert [(v.code, v.details) for v in validate(shrine, spec)] == [
        ("missing_zone", {"kind": "well_yard", "expected": 1, "found": 0})
    ]


def test_a_grove_counts_as_any_zone_does(make_spec):
    spec = make_spec(zones=[{"kind": "grove", "count": 1, "width": 2, "height": 2}])
    assert codes(room(), spec) == ["missing_zone"]
    grove = ("grove", [(4, 2), (5, 2)], [])
    assert validate(zoned(room(), grove), spec) == []
    two = zoned(room(), grove, ("grove", [(4, 4)], []))
    assert [(v.code, v.details) for v in validate(two, spec)] == [
        ("extra_zone", {"kind": "grove", "expected": 1, "found": 2})
    ]


def test_extra_zone_counts_as_missing_zone_does(make_spec):
    spec = make_spec(zones=[{"kind": "house", "count": 1, "width": 2, "height": 2}])
    lot, other = [(1, 2), (2, 2)], [(4, 2), (5, 2)]
    # A pen isn't a house, and a zone kind the spec doesn't list is never too many.
    assert validate(zoned(room(), ("house", lot, []), ("pen", other, [])), spec) == []
    (violation,) = validate(zoned(room(), ("house", lot, []), ("house", other, [])), spec)
    assert (violation.code, violation.details) == (
        "extra_zone",
        {"kind": "house", "expected": 1, "found": 2},
    )
    assert not violation.blocking


def test_zone_unreachable(make_spec):
    spec = make_spec(kit="town", zones=[{"kind": "plaza", "count": 1, "width": 1, "height": 1}])
    plaza = ("plaza", [(5, 3)], ISLAND_REACH)
    assert codes(zoned(room(decor=[ISLAND_MARK]), plaza), spec) == []
    walled_off = zoned(room(decor=[ISLAND_MARK], void=ISLAND_MOAT), plaza)
    assert [(v.code, v.x, v.y, v.details, v.blocking) for v in validate(walled_off, spec)] == [
        ("zone_unreachable", 5, 3, {"kind": "plaza"}, True)
    ]
    # Every zone the map keeps is checked, whether the spec asks for it or not, but one with no
    # reach cells isn't.
    assert codes(walled_off, make_spec(kit="town")) == ["zone_unreachable"]
    unchecked = zoned(room(decor=[ISLAND_MARK], void=ISLAND_MOAT), ("plaza", [(5, 3)], []))
    assert codes(unchecked, spec) == []


def test_a_zone_is_reachable_if_any_of_its_reach_cells_is(make_spec):
    spec = make_spec(kit="town", zones=[{"kind": "plaza", "count": 1, "width": 1, "height": 1}])
    # The boulder blocks its own cell, but the player can stand beside it.
    beside = room(decor=[("boulder", 5, 3)], void=[(4, 3), (6, 3), (5, 2)])
    reach = [(5, 3), (4, 3), (6, 3), (5, 2), (5, 4)]
    assert codes(zoned(beside, ("plaza", [(5, 3)], reach)), spec) == []


def test_generated_zones_pass(make_spec):
    zones = [
        {"kind": "house", "count": 2},
        {"kind": "farm_plot", "count": 2},
        {"kind": "plaza", "count": 1},
        {"kind": "grove", "count": 1},
    ]
    objects = [{"kind": "player_spawn", "count": 1}, {"kind": "cover", "count": 6}]
    for shape in ("rect", "organic"):
        spec = make_spec(
            kit="town", width=30, height=20, shape=shape, doors=2, objects=objects, zones=zones
        )
        for seed in range(10):
            assert validate(generate(spec, Random(seed)), spec) == [], (shape, seed)


def test_every_cell_of_a_blocking_prop_blocks(make_spec):
    from app.models import Decor, Prop

    # A grave at (6, 1) covers (6, 1) and (6, 2), the cells next to the door at (7, 1) and the
    # one below the way to it, so only its two cells together cut the door off.
    spec = make_spec(kit="dungeon")
    open_room = room(doors=[(7, 1)], decor=())
    wall = open_room.model_copy(update={"decor": [Decor(kind="pine", x=5, y=1)]})
    grave = wall.model_copy(update={"props": [Prop(kind="grave", x=6, y=2)]})
    assert validate(grave, make_spec(kit="town")) == []
    tall = open_room.model_copy(update={"props": [Prop(kind="grave", x=6, y=1)]})
    (violation,) = validate(tall, spec)
    assert (violation.code, violation.x, violation.y) == ("door_unreachable", 7, 1)
    # A table three cells long across the room from (1, 2) to (3, 2), with the walls, closes
    # the left part off; one a cell shorter leaves a way round.
    long_room = room(width=5, height=5, doors=[(2, 4)], objects=[("player_spawn", 2, 1)])
    across = long_room.model_copy(update={"props": [Prop(kind="work_table", x=1, y=2)]})
    assert {v.code for v in validate(across, make_spec(kit="factory"))} == {"door_unreachable"}
    shorter = long_room.model_copy(update={"props": [Prop(kind="work_table", x=2, y=2)]})
    assert validate(shorter, make_spec(kit="factory")) == []
    # A kit with no tile for a prop doesn't block with it.
    assert validate(tall, make_spec(kit="town")) == []


def test_blocking_decor_can_cut_off_a_door_and_flat_or_hidden_decor_cannot(make_spec):
    from app.models import Decor

    # Trees at (5, 1) and (6, 2) close off (6, 1), the only way to the door at (7, 1).
    spec = make_spec(kit="town")
    trees = [Decor(kind="bush", x=5, y=1), Decor(kind="pine", x=6, y=2)]
    walled = room(doors=[(7, 1)]).model_copy(update={"decor": trees})
    (violation,) = validate(walled, spec)
    assert (violation.code, violation.x, violation.y) == ("door_unreachable", 7, 1)
    flowers = [Decor(kind="sunflower", x=5, y=1), Decor(kind="weeds", x=6, y=2)]
    assert validate(walled.model_copy(update={"decor": flowers}), spec) == []
    # Decor under an object doesn't show, so it doesn't block either.
    covered = room(doors=[(7, 1)], objects=[SPAWN, ("guard", 5, 1)])
    assert validate(covered.model_copy(update={"decor": trees}), spec) == []


def test_max_density_counts_every_cell_of_a_prop(make_spec):
    from app.models import Prop

    # 8x6 has 24 interior tiles, so 0.25 allows 6: the spawn and two 1x2 graves make 5.
    spec = make_spec(rules=[{"type": "max_density", "max": 0.25}])
    graves = [Prop(kind="grave", x=x, y=2) for x in (2, 4, 6)]
    assert validate(room().model_copy(update={"props": graves[:2]}), spec) == []
    (violation,) = validate(room().model_copy(update={"props": graves}), spec)
    assert violation.code == "max_density"
    assert violation.details["objects"] == 7
