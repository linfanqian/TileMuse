"""Map spec schema: what the LLM produces, and the source of truth for generation and validation.

Pydantic checks the spec's own consistency here. Whether a map satisfies the spec is the
validator's job.
"""

import math
from collections import Counter
from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.kits import kit_names, read_kits, zone_size
from app.models import MAX_SIZE, Boundary, PropKind


class ObjectKind(StrEnum):
    """The fixed object set the generator can place."""

    PLAYER_SPAWN = "player_spawn"
    CHEST = "chest"
    KEY = "key"
    ENEMY = "enemy"
    NPC = "npc"


class ObjectRequirement(BaseModel):
    kind: ObjectKind
    count: int = Field(ge=1, le=64)


# Areas of a scene, as the kits list them. How each fills in, and its size when the spec
# doesn't give one, come from its kit, or another kit that has it.
ZoneKind = Literal[kit_names("zones")]


Label = Annotated[str, Field(min_length=1, max_length=200)]

# Where an arranged zone's pieces go: along its top row, down the column through its mark or at
# that column's top or bottom end, in rows and columns over it, in its four corners, either side
# of its mark, or anywhere in it.
Placement = Literal[
    "top_row",
    "column",
    "column_top",
    "column_bottom",
    "rows",
    "corners",
    "beside_mark",
    "scatter",
]


# Most kinds a zone's piece picks from.
MAX_KINDS = 8


class ZonePiece(BaseModel):
    """Props an arranged zone lays out, each of a kind picked from `kinds`: a seeded number of
    them between the two `count`s, or as many as fit, with `gap` cells between them."""

    kinds: list[PropKind] = Field(min_length=1, max_length=MAX_KINDS)
    place: Placement
    count: tuple[Annotated[int, Field(ge=1)], Annotated[int, Field(ge=1)]] | None = None
    gap: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def check_count(self) -> Self:
        if self.place == "scatter" and self.count is None:
            raise ValueError("scattered pieces need a count")
        if self.count and self.count[0] > self.count[1]:
            raise ValueError(f"count {list(self.count)} runs backward")
        return self


ZoneSize = tuple[Annotated[int, Field(ge=1, le=32)], Annotated[int, Field(ge=1, le=32)]]


# Most zones the LLM suggests for a scene.
MAX_RECIPES = 4
# A suggested zone's kind: lower-case words joined by underscores, as the kits name theirs.
RecipeName = Annotated[str, StringConstraints(pattern=r"^[a-z]+(_[a-z]+)*$", max_length=30)]
# A suggested zone's width or height. Its size is fixed, so it is kept small enough to place.
RecipeSide = Annotated[int, Field(ge=2, le=10)]


class Recipe(BaseModel):
    """A zone the LLM suggests for the scene, laid out as a kit's arranged zone is: props of the
    spec's kit, its mark in the middle and its pieces around it. The LLM never places them."""

    name: RecipeName
    about: Label
    size: tuple[RecipeSide, RecipeSide]
    mark: PropKind
    pieces: Annotated[list[ZonePiece], Field(max_length=6)] = []

    @field_validator("name")
    @classmethod
    def check_name(cls, name: str) -> str:
        if name in get_args(ZoneKind):
            raise ValueError(f"{name} is a kit's zone kind")
        return name

    def kinds(self) -> list[str]:
        """Every prop kind it lays out, its mark first."""
        return [self.mark, *(k for p in self.pieces for k in p.kinds)]


def check_recipes(kit: str, recipes: Sequence[Recipe]) -> None:
    """Raises ValueError unless each recipe has a name of its own and only the kit's props."""
    names = [r.name for r in recipes]
    if len(set(names)) != len(names):
        raise ValueError("each recipe needs a name of its own")
    props = read_kits()[kit].get("props") or {}
    for recipe in recipes:
        foreign = sorted(set(recipe.kinds()) - props.keys())
        if foreign:
            raise ValueError(
                f"{recipe.name} uses props the {kit} kit has none of: {', '.join(foreign)}"
            )


class ZoneRequirement(BaseModel):
    """A zone a spec asks for: one a kit has."""

    kind: ZoneKind
    count: int = Field(ge=1, le=8)
    width: int | None = Field(default=None, ge=1, le=32)
    height: int | None = Field(default=None, ge=1, le=32)

    def size(self, kit: str, recipes: Sequence[Recipe] = ()) -> tuple[int, int]:
        recipe = next((r for r in recipes if r.name == self.kind), None)
        default_w, default_h = recipe.size if recipe else zone_size(kit, self.kind)
        return self.width or default_w, self.height or default_h


class RecipeZone(ZoneRequirement):
    """A zone a kit has, or one of the spec's recipes, which only a zone's own layout asks for."""

    kind: ZoneKind | RecipeName  # type: ignore[assignment]


def _rule_type(name: str) -> Any:
    """A required `type` tag. Pydantic emits a one-value Literal as `const`, which the schema
    sent to Claude drops to a description, so `enum` is added to keep the value constrained."""
    return Field(json_schema_extra={"enum": [name]})


class MaxDensityRule(BaseModel):
    """`objects / interior` may be at most `max`.

    `interior` is the tiles inside the map's outline, whatever is on them: (width - 2) *
    (height - 2) for a rectangle.
    """

    type: Literal["max_density"] = _rule_type("max_density")
    max: float = Field(gt=0, le=1)


class MinDistanceRule(BaseModel):
    """Every two distinct objects, one `a` and one `b`, are at least `tiles` apart.

    Distance is Manhattan. With `a == b`, this spaces out objects of that kind.
    """

    type: Literal["min_distance"] = _rule_type("min_distance")
    a: ObjectKind
    b: ObjectKind
    tiles: int = Field(ge=1, le=256)


# Add a rule type here, then a validator rule and an explainer template for it.
LayoutRule = Annotated[MaxDensityRule | MinDistanceRule, Field(discriminator="type")]


# Field constraints shared by MapSpec and SpecDraft.
Size = Annotated[int, Field(ge=4, le=MAX_SIZE)]
Doors = Annotated[int, Field(ge=1, le=8)]
# Each kind once. Rules: one max_density, and one min_distance per unordered pair of kinds,
# a kind with itself included. These also bound a draft, which isn't checked for repeats.
Objects = Annotated[list[ObjectRequirement], Field(max_length=len(ObjectKind))]
Zones = Annotated[list[ZoneRequirement], Field(max_length=len(get_args(ZoneKind)))]
Recipes = Annotated[list[Recipe], Field(max_length=MAX_RECIPES)]
Rules = Annotated[
    list[LayoutRule], Field(max_length=1 + len(ObjectKind) * (len(ObjectKind) + 1) // 2)
]

# The tile art for a map. Comes from kits.yaml, so adding a kit needs no code change, and the
# schema sent to Claude still lists the allowed values. `theme` stays free text.
Kit = Literal[tuple(read_kits())]

SpecField = Literal[
    "theme",
    "mood",
    "kit",
    "width",
    "height",
    "shape",
    "boundary",
    "decor",
    "doors",
    "objects",
    "zones",
    "rules",
]


def doors_on_wall(length: int) -> int:
    """How many doors fit on a wall. A door is drawn three cells wide, so door centers stay at
    least 2 cells from the corners and at least 3 cells apart."""
    return (length - 2) // 3


def rect_interior(width: int, height: int) -> int:
    """The interior of a rectangular map: the tiles inside its outer walls."""
    return max(width - 2, 0) * max(height - 2, 0)


def density(objects: int, interior: int) -> float:
    """Objects per interior tile, as max_density measures it. The spec and the validator both use
    this, so they agree on edge values. A map with no interior counts as full."""
    if interior == 0:
        return math.inf if objects else 0.0
    return objects / interior


# The map's outline: its whole bounding rectangle, or a seeded blob inside it. An organic map
# has less room than its rectangle, so its spec is checked against the rectangle, the most it
# could hold; a blob too small for the spec falls back to the rectangle.
Shape = Literal["rect", "organic"]

# How thickly the generator scatters decor, like flowers, rocks, and trees, over open ground.
# Only kits with decor tiles get any.
DecorDensity = Literal["none", "sparse", "normal", "lush"]


def _conflict(field: SpecField, message: str) -> PydanticCustomError:
    """Fields that don't fit together, tagged with the field to change, so the editor can show
    the error next to it. FastAPI's 422 keeps the tag in the error's `ctx`."""
    return PydanticCustomError("spec_conflict", message, {"field": field})


class MapSpec(BaseModel):
    theme: Label
    mood: Label
    kit: Kit
    width: Size
    height: Size
    shape: Shape = "rect"
    boundary: Boundary = "wall"
    decor: DecorDensity = "none"
    doors: Doors = 1
    objects: Objects = []
    zones: Zones = []
    rules: Rules = []
    # Zones the LLM suggests for the scene, which the editor places as it does the kit's.
    recipes: Recipes = []

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        check_recipes(self.kit, self.recipes)
        names = [r.name for r in self.recipes]
        # Only a LayoutSpec's zones may name a recipe.
        unknown = sorted({z.kind for z in self.zones} - {*get_args(ZoneKind), *names})
        if unknown:
            raise _conflict("zones", f"no kit or recipe has these zones: {', '.join(unknown)}")
        dupes = [kind for kind, n in Counter(o.kind for o in self.objects).items() if n > 1]
        if dupes:
            raise _conflict(
                "objects", f"each object kind may appear once in objects: {', '.join(dupes)}"
            )
        kit_objects = (read_kits().get(self.kit) or {}).get("objects") or {}
        unsupported = sorted({o.kind.value for o in self.objects} - kit_objects.keys())
        if unsupported:
            raise _conflict(
                "objects",
                f"{self.kit} kit does not have these objects: {', '.join(unsupported)}",
            )
        door_room = 2 * doors_on_wall(self.width) + 2 * doors_on_wall(self.height)
        if self.doors > door_room:
            raise _conflict(
                "doors",
                f"{self.doors} doors do not fit: a {self.width}x{self.height} room has room for "
                f"{door_room}",
            )
        interior = (self.width - 2) * (self.height - 2)
        total = sum(o.count for o in self.objects)
        if total > interior:
            raise _conflict("objects", f"{total} objects do not fit in {interior} interior tiles")
        zone_dupes = [kind for kind, n in Counter(z.kind for z in self.zones).items() if n > 1]
        if zone_dupes:
            raise _conflict(
                "zones", f"each zone kind may appear once in zones: {', '.join(zone_dupes)}"
            )
        for zone in self.zones:
            zone_w, zone_h = zone.size(self.kit, self.recipes)
            # A zone keeps a ring of floor around it, and that ring stays off the cells just
            # inside the walls, where the doors' entrances are.
            if zone_w > self.width - 6 or zone_h > self.height - 6:
                raise _conflict(
                    "zones",
                    f"a {zone_w}x{zone_h} {zone.kind} does not fit in a "
                    f"{self.width}x{self.height} map",
                )
        zone_area = sum(z.count * math.prod(z.size(self.kit, self.recipes)) for z in self.zones)
        if total + zone_area > interior:
            raise _conflict(
                "objects",
                f"{total} objects and {zone_area} zone tiles do not fit in {interior} interior "
                "tiles",
            )
        counts = {o.kind: o.count for o in self.objects}
        # One max_density, and one min_distance per unordered pair of kinds.
        keys = [
            frozenset((r.a, r.b)) if isinstance(r, MinDistanceRule) else r.type for r in self.rules
        ]
        if len(set(keys)) != len(keys):
            raise _conflict("rules", "rules may not repeat a max_density or a min_distance pair")
        # Farthest apart two interior tiles can be. Only rules out specs where no single pair
        # fits; whether all `count` objects fit at once is left to the validator.
        max_distance = (self.width - 3) + (self.height - 3)
        for rule in self.rules:
            if (
                isinstance(rule, MaxDensityRule)
                and density(total, rect_interior(self.width, self.height)) > rule.max
            ):
                raise _conflict(
                    "rules",
                    f"max_density {rule.max} allows fewer than the {total} required objects",
                )
            if isinstance(rule, MinDistanceRule):
                missing = sorted({rule.a, rule.b} - counts.keys())
                if missing:
                    raise _conflict(
                        "rules", f"min_distance uses kinds not in objects: {', '.join(missing)}"
                    )
                if rule.a == rule.b and counts[rule.a] < 2:
                    raise _conflict(
                        "rules", f"min_distance between {rule.a} objects needs at least 2"
                    )
                if rule.tiles > max_distance:
                    raise _conflict(
                        "rules", f"min_distance of {rule.tiles} exceeds the room's {max_distance}"
                    )
        return self


class LayoutSpec(MapSpec):
    """A spec for one zone's own layout, which may be one of its recipes."""

    zones: Annotated[list[RecipeZone], Field(max_length=1)] = []  # type: ignore[assignment]


class SpecDraft(BaseModel):
    """A MapSpec being filled in by the interview. None means not decided yet.

    Each field is checked on its own. Whether the fields fit together is checked by `to_spec`.
    """

    theme: Label | None = None
    mood: Label | None = None
    kit: Kit | None = None
    width: Size | None = None
    height: Size | None = None
    shape: Shape | None = None
    boundary: Boundary | None = None
    decor: DecorDensity | None = None
    doors: Doors | None = None
    objects: Objects | None = None
    zones: Zones | None = None
    rules: Rules | None = None

    def missing(self) -> list[SpecField]:
        return [field for field in get_args(SpecField) if getattr(self, field) is None]

    def to_spec(self) -> MapSpec | None:
        """The spec once every field is set. Raises ValidationError if they don't fit together."""
        if self.missing():
            return None
        return MapSpec.model_validate(self.model_dump())
