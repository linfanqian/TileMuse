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
