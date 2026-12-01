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
