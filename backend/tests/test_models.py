import pytest
from pydantic import ValidationError

from app.models import GameMap, Ground, Tile


def test_ground_defaults_to_none():
    assert GameMap(width=2, height=1, tiles=[[Tile.FLOOR] * 2]).ground is None


def test_ground_must_match_the_map_size():
    tiles = [[Tile.FLOOR] * 2]
    GameMap(width=2, height=1, tiles=tiles, ground=[[Ground.GRASS, Ground.DIRT]])
    with pytest.raises(ValidationError, match="ground must be 1 rows of 2"):
        GameMap(width=2, height=1, tiles=tiles, ground=[[Ground.GRASS]])
    with pytest.raises(ValidationError, match="ground must be 1 rows of 2"):
        GameMap(width=2, height=1, tiles=tiles, ground=[])


def test_a_building_door_must_be_on_the_building():
    from app.models import Building

    assert Building(x=0, y=0, width=3, height=2, door=2).door_cell() == (2, 1)
    with pytest.raises(ValidationError, match="door 3 is past"):
        Building(x=0, y=0, width=3, height=2, door=3)


def test_a_building_must_be_on_the_map():
    from app.models import Building

    tiles = [[Tile.FLOOR] * 4 for _ in range(3)]
    GameMap(
        width=4, height=3, tiles=tiles, buildings=[Building(x=1, y=1, width=3, height=2, door=0)]
    )
    with pytest.raises(ValidationError, match="outside the map"):
        GameMap(
            width=4,
            height=3,
            tiles=tiles,
            buildings=[Building(x=2, y=1, width=3, height=2, door=0)],
        )


def test_a_crop_must_be_on_the_map_at_a_real_stage():
    from app.models import Crop

    tiles = [[Tile.FLOOR] * 4 for _ in range(3)]
    GameMap(width=4, height=3, tiles=tiles, crops=[Crop(plant="corn", stage=3, x=3, y=2)])
    with pytest.raises(ValidationError, match="corn at \\(4, 2\\) is outside the map"):
        GameMap(width=4, height=3, tiles=tiles, crops=[Crop(plant="corn", stage=1, x=4, y=2)])
    with pytest.raises(ValidationError):
        Crop(plant="corn", stage=4, x=0, y=0)


def test_animals_stand_anywhere_on_the_map():
    from app.models import Animal

    tiles = [[Tile.FLOOR] * 4 for _ in range(3)]
    GameMap(width=4, height=3, tiles=tiles, animals=[Animal(kind="cow", x=3, y=2)])
    with pytest.raises(ValidationError, match="cow at"):
        GameMap(width=4, height=3, tiles=tiles, animals=[Animal(kind="cow", x=4, y=2)])


def test_a_map_saved_with_animals_in_their_pens_has_them_on_the_same_cells():
    from app.models import Animal

    pen = {"kind": "pen", "x": 1, "y": 0, "width": 4, "height": 3, "door": 1}
    saved = {
        "width": 6,
        "height": 3,
        "tiles": [[Tile.FLOOR] * 6 for _ in range(3)],
        "buildings": [{**pen, "animals": [{"kind": "cow", "dx": 2, "dy": 1}]}],
        "animals": [{"kind": "sheep", "x": 0, "y": 0}],
    }
    game_map = GameMap.model_validate(saved)
    assert game_map.animals == [Animal(kind="sheep", x=0, y=0), Animal(kind="cow", x=3, y=1)]


def test_a_pen_has_a_yard_and_its_gate_off_the_corners():
    from app.models import Building

    for width, height, door in [(4, 3, 0), (4, 3, 3), (4, 2, 1)]:
        with pytest.raises(ValidationError, match="gate off the fence's corners"):
            Building(kind="pen", x=0, y=0, width=width, height=height, door=door)
    Building(kind="house", x=0, y=0, width=4, height=2, door=0)


def test_decor_must_be_on_the_map():
    from app.models import Decor

    tiles = [[Tile.FLOOR] * 3 for _ in range(2)]
    GameMap(width=3, height=2, tiles=tiles, decor=[Decor(kind="pine", x=2, y=1)])
    with pytest.raises(ValidationError, match="decor 'pine' at \\(3, 1\\) is outside the map"):
        GameMap(width=3, height=2, tiles=tiles, decor=[Decor(kind="pine", x=3, y=1)])


def test_a_prop_is_kept_at_its_top_left_cell_on_the_map():
    from app.models import Prop

    tiles = [[Tile.FLOOR] * 3 for _ in range(2)]
    # Its footprint comes from the kit, so only its top-left cell is checked here.
    GameMap(width=3, height=2, tiles=tiles, props=[Prop(kind="work_table", x=2, y=1)])
    with pytest.raises(ValidationError, match="prop 'grave' at \\(0, 2\\) is outside the map"):
        GameMap(width=3, height=2, tiles=tiles, props=[Prop(kind="grave", x=0, y=2)])
    # Maps saved before props existed have none.
    assert GameMap.model_validate({"width": 3, "height": 2, "tiles": tiles}).props == []


def test_a_zone_holds_what_carries_its_index_and_never_partly_overlaps_another():
    from app.models import Decor, MapZone, Prop

    tiles = [[Tile.FLOOR] * 4 for _ in range(2)]
    zones = [
        MapZone(kind="plaza", cells=[(x, y) for x in range(3) for y in range(2)]),
        MapZone(kind="shrine", cells=[(0, 0), (1, 0)], reach=[(0, 0), (0, 1)]),
    ]
    props = [Prop(kind="well", x=0, y=0, zone=1), Prop(kind="barrel", x=3, y=0)]
    decor = [Decor(kind="sprout", x=2, y=1, zone=0)]
    game_map = GameMap(width=4, height=2, tiles=tiles, props=props, decor=decor, zones=zones)
    assert [p.zone for p in game_map.props] == [1, None]
    assert GameMap.model_validate_json(game_map.model_dump_json()) == game_map
    with pytest.raises(ValidationError, match="Prop at \\(0, 0\\) is in zone 1, which the map"):
        GameMap(width=4, height=2, tiles=tiles, props=props, zones=zones[:1])
    with pytest.raises(ValidationError, match="'plaza' and 'grove' partly overlap"):
        GameMap(
            width=4,
            height=2,
            tiles=tiles,
            zones=[zones[0], MapZone(kind="grove", cells=[(2, 0), (3, 0)])],
        )
    with pytest.raises(ValidationError, match="zone 'grove' covers \\(4, 0\\), outside"):
        GameMap(width=4, height=2, tiles=tiles, zones=[MapZone(kind="grove", cells=[(4, 0)])])
    with pytest.raises(ValidationError):
        Prop(kind="well", x=0, y=0, zone=-1)


def test_decor_off_the_floor_is_dropped():
    from app.models import Decor

    tiles = [[Tile.FLOOR, Tile.WALL, Tile.DOOR, Tile.VOID]]
    decor = [Decor(kind="pine", x=x, y=0) for x in range(4)]
    game_map = GameMap(width=4, height=1, tiles=tiles, decor=decor)
    assert game_map.decor == [Decor(kind="pine", x=0, y=0)]


def test_a_map_saved_with_decor_no_kit_has_loads_without_it():
    from app.models import Decor

    tiles = [[Tile.FLOOR] * 2]
    decor = [{"kind": "tree", "x": 0, "y": 0}, {"kind": "pine", "x": 1, "y": 0}]
    game_map = GameMap.model_validate({"width": 2, "height": 1, "tiles": tiles, "decor": decor})
    assert game_map.decor == [Decor(kind="pine", x=1, y=0)]


def test_buildings_cover_at_most_the_map():
    from app.models import Building

    tiles = [[Tile.FLOOR] * 4 for _ in range(4)]
    houses = [Building(x=0, y=0, width=3, height=3, door=1)] * 2
    with pytest.raises(ValidationError, match="buildings cover more cells than the map has"):
        GameMap(width=4, height=4, tiles=tiles, buildings=houses)


def test_many_zones_on_one_cell_are_checked_pair_by_pair_up_the_nesting():
    from app.models import MAX_OBJECTS, MapZone

    tiles = [[Tile.FLOOR]]
    # Each lies in the next, so a check of every pair would take some MAX_OBJECTS² / 2 of them.
    zones = [MapZone(kind="plaza", cells=[(0, 0)])] * MAX_OBJECTS
    assert len(GameMap(width=1, height=1, tiles=tiles, zones=zones).zones) == MAX_OBJECTS
