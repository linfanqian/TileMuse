"""Shared contracts between pipeline stages. Imports nothing from app."""

from enum import IntEnum
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

# The largest width or height of any map, shared with MapSpec. It bounds what the API accepts.
MAX_SIZE = 128
# One object per cell of the largest map.
MAX_OBJECTS = MAX_SIZE * MAX_SIZE


class Tile(IntEnum):
    FLOOR = 0
    WALL = 1
    DOOR = 2
    # Not part of the map: it gives a map an outline other than its bounding rectangle. Nothing
    # is drawn there, and a player or object can't be there.
    VOID = 3


class Ground(IntEnum):
    """What the ground looks like on a cell, apart from whether it can be walked on. Only kits
    with ground tiles draw it; the rest draw their floor everywhere."""

    GRASS = 0
    DIRT = 1


class MapObject(BaseModel):
    kind: str
    x: int
    y: int


class Zone(BaseModel):
    """An area with a purpose, like a house lot or a farm plot: a rectangle of floor, from its
    top-left cell."""

    kind: str
    x: int
    y: int
    width: int = Field(ge=1)
    height: int = Field(ge=1)


# What surrounds the map: the kit's walls, or a forest of trees on the walls and the void.
Boundary = Literal["wall", "forest"]


class GameMap(BaseModel):
    width: int = Field(ge=1, le=MAX_SIZE)
    height: int = Field(ge=1, le=MAX_SIZE)
    # tiles[y][x]. Bounded here too, so an oversized list is refused before each tile is checked.
    tiles: list[Annotated[list[Tile], Field(max_length=MAX_SIZE)]] = Field(max_length=MAX_SIZE)
    objects: list[MapObject] = Field(default=[], max_length=MAX_OBJECTS)
    # ground[y][x], laid under the tiles. None is grass everywhere.
    ground: list[Annotated[list[Ground], Field(max_length=MAX_SIZE)]] | None = Field(
        default=None, max_length=MAX_SIZE
    )
    boundary: Boundary = "wall"
    zones: list[Zone] = Field(default=[], max_length=MAX_OBJECTS)

    @model_validator(mode="after")
    def check_shape(self) -> Self:
        for name, grid in (
            ("tiles", self.tiles),
            ("ground", self.tiles if self.ground is None else self.ground),
        ):
            if len(grid) != self.height or any(len(row) != self.width for row in grid):
                raise ValueError(f"{name} must be {self.height} rows of {self.width}")
        for obj in self.objects:
            if not (0 <= obj.x < self.width and 0 <= obj.y < self.height):
                raise ValueError(f"object {obj.kind!r} at ({obj.x}, {obj.y}) is outside the map")
        for zone in self.zones:
            if not (
                0 <= zone.x
                and 0 <= zone.y
                and zone.x + zone.width <= self.width
                and zone.y + zone.height <= self.height
            ):
                raise ValueError(f"zone {zone.kind!r} at ({zone.x}, {zone.y}) is outside the map")
        return self


class Violation(BaseModel):
    code: str
    x: int | None = None
    y: int | None = None
    details: dict[str, Any] = {}
    # True for a hard rule, one that makes the map unplayable. The editor undoes an edit that
    # breaks one. Other rules are listed as issues the user can fix or accept.
    blocking: bool = False


class Explanation(BaseModel):
    code: str
    text: str
