from app.models import Tile
from app.tileset import load_tileset
from app.walkable import BLOCKING_KINDS, exits, interior, outside_sides, reachable

F, W, D, V = Tile.FLOOR, Tile.WALL, Tile.DOOR, Tile.VOID
ROOM = [
    [W, W, D, W],
    [W, F, F, W],
    [W, F, F, W],
    [W, W, W, W],
]


def test_exits_are_the_doors_on_the_outer_wall():
    tiles = [
        [D, W, D, W],  # A corner door counts: it is on the outer wall.
        [W, D, F, D],  # The door at (1, 1) is inside the room, so it leads nowhere.
        [W, F, F, W],
        [W, D, W, W],
    ]
    assert exits(tiles) == [(0, 0), (2, 0), (3, 1), (1, 3)]
    assert exits(ROOM) == [(2, 0)]
    assert exits([[F, F], [F, F]]) == []


def test_exits_follow_the_outline_not_the_rectangle():
    # A short row: the door above its missing cell touches the outside though it isn't on the
    # rectangle's edge.
    tiles = [
        [W, W, W, W],
        [W, F, D, W],
        [W, F],
        [W, W, W, W],
    ]
    assert exits(tiles) == [(2, 1)]


def test_a_door_beside_a_hole_that_runs_into_the_map_leads_nowhere():
    tiles = [
        [W, W, W, W, W],
        [W, V, V, V, W],
        [W, F, D, F, W],
        [D, V, F, F, W],
        [W, W, W, W, W],
    ]
    # (2, 2) faces only the hole above it; (0, 3) faces a hole too, but its left side is out.
    assert exits(tiles) == [(0, 3)]


def test_void_is_outside_the_map():
    # An L-shaped room: the top-right corner is cut away.
    tiles = [
        [W, W, D, V, V],
        [W, F, F, W, V],
        [W, F, F, D, W],
        [W, W, W, W, W],
    ]
    assert outside_sides(tiles, (3, 1)) == (True, False, False, True)
    assert exits(tiles) == [(2, 0)]
    assert interior(tiles) == 5  # The door at (3, 2) has no side outside, so it is inside.
    assert reachable(tiles, set(), (1, 1)) == {(1, 1), (2, 1), (1, 2), (2, 2), (2, 0), (3, 2)}
    assert reachable(tiles, set(), (4, 0)) == set()


def test_interior_of_a_rectangle():
    assert interior(ROOM) == 4
    assert interior([[F] * 5 for _ in range(3)]) == 3
    assert interior([[F, F], [F, F]]) == 0


def test_outside_sides_are_top_bottom_left_right():
    assert outside_sides(ROOM, (0, 0)) == (True, False, True, False)
    assert outside_sides(ROOM, (3, 3)) == (False, True, False, True)
    assert outside_sides(ROOM, (1, 1)) == (False, False, False, False)


def test_reaches_floors_and_doors_but_not_walls():
    assert reachable(ROOM, set(), (1, 1)) == {(1, 1), (2, 1), (1, 2), (2, 2), (2, 0)}


def test_blocked_cells_stop_the_player():
    assert reachable(ROOM, {(2, 1), (1, 2)}, (1, 1)) == {(1, 1)}


def test_blocked_start_reaches_nothing():
    assert reachable(ROOM, {(1, 1)}, (1, 1)) == set()


def test_start_on_a_wall_reaches_nothing():
    assert reachable(ROOM, set(), (1, 0)) == set()


def test_blocking_kinds_match_the_kit_tiles():
    tileset = load_tileset()
    entries = {entry.name: entry for entry in tileset.catalog.entries}
    for kit in tileset.kits.values():
        for kind, names in kit.objects.items():
            for name in names:
                assert entries[name].blocking == (kind in BLOCKING_KINDS), name
