"""Shared contracts between pipeline stages. Imports nothing from app but kits."""

import itertools
from enum import IntEnum
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import BaseModel, Field, field_validator, model_validator

from app.kits import kit_names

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
    PAVED = 3  # A paved zone's cells, such as a plaza's.


class MapObject(BaseModel):
    kind: str
    x: int
    y: int
    # The zone it is in, by index into the map's zones.
    zone: int | None = Field(default=None, ge=0)
    # Concrete sprite variant (catalog name in the kit's objects[kind]), preserved across moves.
    variant: str | None = None


class Zone(BaseModel):
    """Where the generator fills in a zone, like a house lot or a farm plot: a rectangle of floor,
    from its top-left cell. The map keeps what it fills in as a MapZone."""

    kind: str
    x: int
    y: int
    width: int = Field(ge=1)
    height: int = Field(ge=1)


AnimalKind = Literal[kit_names("animals")]


class Animal(BaseModel):
    """An animal on a cell, in a pen's yard or anywhere else. Animals don't block movement."""

    kind: AnimalKind
    x: int
    y: int
    # The zone it is in, by index into the map's zones.
    zone: int | None = Field(default=None, ge=0)


BuildingKind = Literal["house", "pen"]
# Each building's smallest and largest width and height. The generator builds within them, and
# the editor places within them.
BUILDING_SIZES: dict[BuildingKind, tuple[tuple[int, int], tuple[int, int]]] = {
    "house": ((3, 3), (5, 3)),  # Two rows of roof over a row of wall.
    "pen": ((3, 3), (MAX_SIZE, MAX_SIZE)),  # A fence around at least one yard cell.
}


class Building(BaseModel):
    """A rectangle from its top-left cell, with a door on its bottom row `door` cells from the
    left. A house blocks movement all over but at its door. A pen is a fence around a yard: only
    its edge blocks, and the door is its gate."""

    kind: BuildingKind = "house"
    x: int
    y: int
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    door: int = Field(ge=0)
    # The zone it is in, by index into the map's zones.
    zone: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_door(self) -> Self:
        if self.door >= self.width:
            raise ValueError(f"door {self.door} is past the {self.width}-cell-wide {self.kind}")
        if self.kind == "pen" and not (self.height >= 3 and 0 < self.door < self.width - 1):
            raise ValueError("a pen needs a yard, and its gate off the fence's corners")
        return self

    def in_yard(self, x: int, y: int) -> bool:
        """Inside a pen's fence."""
        if self.kind != "pen":
            return False
        return self.x < x < self.x + self.width - 1 and self.y < y < self.y + self.height - 1

    def door_cell(self) -> tuple[int, int]:
        return self.x + self.door, self.y + self.height - 1


CropPlant = Literal[kit_names("crops")]
CROP_STAGES = 3


class Crop(BaseModel):
    """A plant growing on a cell, from stage 1, a sprout, to CROP_STAGES, ripe. Crops don't
    block movement."""

    plant: CropPlant
    stage: int = Field(ge=1, le=CROP_STAGES)
    x: int
    y: int
    # The zone it is in, by index into the map's zones.
    zone: int | None = Field(default=None, ge=0)


DecorKind = Literal[kit_names("decor")]


class Decor(BaseModel):
    """A small detail on the ground, like a flower or a tree. It is drawn, and blocks if its
    kit's tile does, only on open floor: a wall, door, building, object, or prop on its cell hides
    it."""

    kind: DecorKind
    x: int
    y: int
    # The zone it is in, by index into the map's zones.
    zone: int | None = Field(default=None, ge=0)


PropKind = Literal[kit_names("props")]


class Prop(BaseModel):
    """Furniture or scenery that may cover more than one cell, like a grave or a long table. It
    is kept once, at its top-left cell; its kit's tile says how many cells it covers and whether
    it blocks. A kind its kit has no tile for covers one cell and isn't drawn."""

    kind: PropKind
    x: int
    y: int
    # The zone it is in, by index into the map's zones.
    zone: int | None = Field(default=None, ge=0)


class MapZone(BaseModel):
    """A zone of the map: a group of things with a purpose, like a library's shelves and table or
    a pen and its sheep, and the cells it covers, in any shape. What is in it, all within its
    cells, carries its index in the map's zones as `zone`, and the ground on its cells goes with
    it. A zone may lie within another's cells, but never partly. The player must be able to reach
    one of its `reach` cells, if it has any, the first of them standing for it."""

    kind: str = Field(min_length=1, max_length=40)
    cells: list[tuple[int, int]] = Field(min_length=1, max_length=MAX_OBJECTS)
    reach: list[tuple[int, int]] = Field(default=[], max_length=MAX_OBJECTS)


# What surrounds the map: the kit's walls, or its forest pieces drawn as walls.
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
    buildings: list[Building] = Field(default=[], max_length=MAX_OBJECTS)
    animals: list[Animal] = Field(default=[], max_length=MAX_OBJECTS)
    crops: list[Crop] = Field(default=[], max_length=MAX_OBJECTS)
    decor: list[Decor] = Field(default=[], max_length=MAX_OBJECTS)
    props: list[Prop] = Field(default=[], max_length=MAX_OBJECTS)
    zones: list[MapZone] = Field(default=[], max_length=MAX_OBJECTS)

    @model_validator(mode="before")
    @classmethod
    def lift_pen_animals(cls, data: Any) -> Any:
        """A map saved when animals belonged to a pen, `dx` and `dy` from its top-left, has them
        on the map instead, on the same cells."""
        if not isinstance(data, dict) or not isinstance(data.get("buildings"), list):
            return data
        lifted = [
            {"kind": a.get("kind"), "x": b["x"] + a["dx"], "y": b["y"] + a["dy"]}
            for b in data["buildings"]
            if isinstance(b, dict) and isinstance(b.get("animals"), list)
            for a in b["animals"]
            if isinstance(a, dict)
            and all(isinstance(n, int) for n in (b.get("x"), b.get("y"), a.get("dx"), a.get("dy")))
        ]
        if not lifted:
            return data
        return {**data, "animals": [*(data.get("animals") or []), *lifted]}

    @field_validator("decor", mode="before")
    @classmethod
    def drop_retired_decor(cls, decor: Any) -> Any:
        """A map saved with decor no kit has any more loads without it."""
        if not isinstance(decor, list):
            return decor
        kinds = get_args(DecorKind)
        return [d for d in decor if not isinstance(d, dict) or d.get("kind") in kinds]

    def _check_zones(self) -> None:
        things = [
            *self.objects,
            *self.buildings,
            *self.animals,
            *self.crops,
            *self.decor,
            *self.props,
        ]
        for thing in things:
            if thing.zone is not None and thing.zone >= len(self.zones):
                raise ValueError(
                    f"{type(thing).__name__} at ({thing.x}, {thing.y}) is in zone {thing.zone}, "
                    "which the map lacks"
                )
        if sum(len(z.cells) for z in self.zones) > MAX_OBJECTS:
            raise ValueError("the zones cover too many cells")
        covers: dict[tuple[int, int], list[int]] = {}
        for i, zone in enumerate(self.zones):
            for x, y in zone.cells:
                if not (0 <= x < self.width and 0 <= y < self.height):
                    raise ValueError(f"zone {zone.kind!r} covers ({x}, {y}), outside the map")
                covers.setdefault((x, y), []).append(i)
        cells = [set(z.cells) for z in self.zones]
        # The zones on a cell must each lie within the next larger, so only those pairs are
        # checked: at most one per zone on each cell.
        pairs = {
            (a, b)
            for zs in covers.values()
            for a, b in itertools.pairwise(sorted(zs, key=lambda i: (len(cells[i]), i)))
        }
        for a, b in pairs:
            if not cells[a] <= cells[b]:
                kinds = self.zones[min(a, b)].kind, self.zones[max(a, b)].kind
                raise ValueError(f"zones {kinds[0]!r} and {kinds[1]!r} partly overlap")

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
        for a in self.animals:
            if not (0 <= a.x < self.width and 0 <= a.y < self.height):
                raise ValueError(f"{a.kind} at ({a.x}, {a.y}) is outside the map")
        for crop in self.crops:
            if not (0 <= crop.x < self.width and 0 <= crop.y < self.height):
                raise ValueError(f"{crop.plant} at ({crop.x}, {crop.y}) is outside the map")
        for d in self.decor:
            if not (0 <= d.x < self.width and 0 <= d.y < self.height):
                raise ValueError(f"decor {d.kind!r} at ({d.x}, {d.y}) is outside the map")
        for prop in self.props:
            if not (0 <= prop.x < self.width and 0 <= prop.y < self.height):
                raise ValueError(f"prop {prop.kind!r} at ({prop.x}, {prop.y}) is outside the map")
        self._check_zones()
        # Decor only stands on floor: painting a wall, door or void over it clears it.
        self.decor = [d for d in self.decor if self.tiles[d.y][d.x] == Tile.FLOOR]
        for b in self.buildings:
            if not (
                0 <= b.x
                and 0 <= b.y
                and b.x + b.width <= self.width
                and b.y + b.height <= self.height
            ):
                raise ValueError(f"{b.kind!r} at ({b.x}, {b.y}) is outside the map")
        # Buildings never overlap, so together they cover at most the map. Capping their area
        # keeps a request from making each stage walk the same cells over and over.
        if sum(b.width * b.height for b in self.buildings) > self.width * self.height:
            raise ValueError("buildings cover more cells than the map has")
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


def cut_zone(game_map: GameMap, index: int) -> GameMap:
    """A zone of the map as a map of its own: the box around its cells, all floor, with the ground
    on its cells and what is in it, from the box's top-left cell. It is the first of its zones,
    and the zones within it follow."""
    zone = game_map.zones[index]
    inside = set(zone.cells)
    left, top = min(x for x, _ in inside), min(y for _, y in inside)
    width = max(x for x, _ in inside) - left + 1
    height = max(y for _, y in inside) - top + 1
    kept = [index] + [
        i for i, z in enumerate(game_map.zones) if i != index and set(z.cells) <= inside
    ]
    renumber = {old: new for new, old in enumerate(kept)}

    def moved[T: (MapObject, Building, Animal, Crop, Decor, Prop)](things: list[T]) -> list[T]:
        return [
            t.model_copy(update={"x": t.x - left, "y": t.y - top, "zone": renumber[t.zone]})
            for t in things
            if t.zone in renumber
        ]

    def shifted(cells: list[tuple[int, int]]) -> list[tuple[int, int]]:
        return [(x - left, y - top) for x, y in cells]

    ground = game_map.ground and [
        [
            game_map.ground[y + top][x + left] if (x + left, y + top) in inside else Ground.GRASS
            for x in range(width)
        ]
        for y in range(height)
    ]
    return GameMap(
        width=width,
        height=height,
        tiles=[[Tile.FLOOR] * width for _ in range(height)],
        ground=ground or None,
        objects=moved(game_map.objects),
        buildings=moved(game_map.buildings),
        animals=moved(game_map.animals),
        crops=moved(game_map.crops),
        decor=moved(game_map.decor),
        props=moved(game_map.props),
        zones=[
            MapZone(kind=z.kind, cells=shifted(z.cells), reach=shifted(z.reach))
            for z in (game_map.zones[i] for i in kept)
        ],
    )
