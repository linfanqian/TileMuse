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
    TILLED = 2  # A farm row, which crops grow on.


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


class Building(BaseModel):
    """A house: a rectangle from its top-left cell that blocks movement, except for its door, on
    its bottom row `door` cells from the left."""

    kind: str = "house"
    x: int
    y: int
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    door: int = Field(ge=0)

    @model_validator(mode="after")
    def check_door(self) -> Self:
        if self.door >= self.width:
            raise ValueError(f"door {self.door} is past the {self.width}-cell-wide {self.kind}")
        return self

    def door_cell(self) -> tuple[int, int]:
        return self.x + self.door, self.y + self.height - 1


CropPlant = Literal["carrot", "turnip", "corn", "tomato", "cabbage", "wheat"]
CROP_STAGES = 3


class Crop(BaseModel):
    """A plant growing on a cell, from stage 1, a sprout, to CROP_STAGES, ripe. Crops don't
    block movement."""

    plant: CropPlant
    stage: int = Field(ge=1, le=CROP_STAGES)
    x: int
    y: int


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
    buildings: list[Building] = Field(default=[], max_length=MAX_OBJECTS)
    crops: list[Crop] = Field(default=[], max_length=MAX_OBJECTS)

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
        for crop in self.crops:
            if not (0 <= crop.x < self.width and 0 <= crop.y < self.height):
                raise ValueError(f"{crop.plant} at ({crop.x}, {crop.y}) is outside the map")
        for zone in self.zones:
            if not (
                0 <= zone.x
                and 0 <= zone.y
                and zone.x + zone.width <= self.width
                and zone.y + zone.height <= self.height
            ):
                raise ValueError(f"zone {zone.kind!r} at ({zone.x}, {zone.y}) is outside the map")
        for b in self.buildings:
            if not (
                0 <= b.x
                and 0 <= b.y
                and b.x + b.width <= self.width
                and b.y + b.height <= self.height
            ):
                raise ValueError(f"{b.kind!r} at ({b.x}, {b.y}) is outside the map")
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
