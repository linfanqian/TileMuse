"""Shared tile data: the labeled catalog and one kit per theme.

The catalog says what each tile is. A kit says which tiles a theme uses, and may pick tiles from
any pack. Loading runs every check, so bad data fails here and not in a later stage.
"""

from collections.abc import Sequence
from functools import lru_cache
from typing import Annotated, Any, Literal, Self, get_args

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from app.kits import ASSETS, read_kits
from app.models import CROP_STAGES, AnimalKind, Boundary, CropPlant, DecorKind, PropKind
from app.spec import ObjectKind, Recipe, ZoneKind, ZonePiece, ZoneSize
from app.walkable import BLOCKING_KINDS

Kind = Literal["floor", "wall", "door", "object", "decor", "character", "item"]
Confidence = Literal["high", "medium", "low"]
Side = Literal["top", "bottom", "left", "right"]
# An inner corner is a wall where the outline turns inward, with the outside only at one
# diagonal. It is named for the corner its bend is in, across from that diagonal.
WallPiece = Literal[
    "top",
    "bottom",
    "left",
    "right",
    "corner_tl",
    "corner_tr",
    "corner_bl",
    "corner_br",
    "inner_tl",
    "inner_tr",
    "inner_bl",
    "inner_br",
]

# The catalog kind each object's tile must have.
OBJECT_TILE_KINDS: dict[ObjectKind, Kind] = {
    ObjectKind.PLAYER_SPAWN: "character",
    ObjectKind.CHEST: "object",
    ObjectKind.KEY: "item",
    ObjectKind.ENEMY: "character",
    ObjectKind.NPC: "character",
}
# Object kinds every kit must supply; actor kinds (enemy, npc) are optional per tileset.
CORE_OBJECTS: tuple[ObjectKind, ...] = (
    ObjectKind.PLAYER_SPAWN,
    ObjectKind.CHEST,
    ObjectKind.KEY,
)


class TileEntry(BaseModel):
    id: int = Field(ge=0)  # 0-based cell on the sheet. Not unique: openings share tiles.
    name: str  # The unique key. Kits refer to entries by this.
    kind: Kind
    themes: list[str]
    blocking: bool
    footprint: tuple[int, int] = (1, 1)  # width, height in tiles
    parts: list[int] = []  # left to right, top to bottom; empty for a one-tile entry
    wall_role: str | None = None
    tags: list[str] = []
    confidence: Confidence  # kits may only use high entries
    note: str = ""

    @model_validator(mode="after")
    def check_parts(self) -> Self:
        width, height = self.footprint
        if len(self.parts) != width * height and (self.parts or (width, height) != (1, 1)):
            raise ValueError(f"{self.name}: {len(self.parts)} parts for a {width}x{height} entry")
        return self


class Catalog(BaseModel):
    image: str
    tile_size: int = Field(gt=0)
    columns: int = Field(gt=0)
    rows: int = Field(gt=0)
    entries: list[TileEntry]

    @model_validator(mode="after")
    def check_entries(self) -> Self:
        names = [e.name for e in self.entries]
        if len(set(names)) != len(names):
            dupes = sorted({n for n in names if names.count(n) > 1})
            raise ValueError(f"entry names must be unique: {', '.join(dupes)}")
        tile_count = self.columns * self.rows
        for entry in self.entries:
            if not all(0 <= tile < tile_count for tile in (entry.id, *entry.parts)):
                raise ValueError(f"{entry.name}: uses a tile outside the {tile_count}-tile sheet")
        return self


# A dirt piece names the sides or, for inner corners, the one corner where grass shows.
DirtPiece = Literal[
    "tl", "t", "tr", "l", "r", "bl", "b", "br", "inner_tl", "inner_tr", "inner_bl", "inner_br"
]


# House pieces: rows of roof over a row of eaves over a row of wall, with the door and windows.
HousePiece = Literal[
    "roof_l", "roof", "roof_r", "roof_vent", "eave_l", "eave", "eave_r",
    "wall_l", "wall", "wall_r", "window", "door",
]  # fmt: skip


# Tilled row pieces: the top end, middle, and bottom end of a row running down, the left end,
# middle, and right end of one running across, and a lone patch.
TilledPiece = Literal["t", "v", "b", "l", "h", "r", "single"]

# The fence posts on the left and the right of a pen's gate.
GatePost = Literal["left", "right"]

# How a zone fills in: a house, a pen of animals, tilled rows of crops, a grove of trees, or
# props arranged around a mark. The generator and validator know
# only these; zones are named in data.
ZoneFill = Literal["house", "pen", "tilled", "grove", "arrange"]
# The cells of its box a zone covers: all of them, or all but the four corners.
ZoneShape = Literal["box", "rounded"]
# The kit field each fill draws its pieces from.
FILL_PIECES: dict[ZoneFill, str] = {
    "house": "house",
    "pen": "animals",
    "tilled": "tilled",
    "grove": "decor",
    "arrange": "props",
}


class ZoneEntry(BaseModel):
    fill: ZoneFill
    # Width and height when the spec doesn't give them.
    size: ZoneSize
    # The smallest and largest sizes the editor may place it at, if it may be sized at all. A
    # house or pen is sized as its building is.
    smallest: ZoneSize | None = None
    largest: ZoneSize | None = None
    shape: ZoneShape = "box"
    about: str = Field(min_length=1)  # describes the zone to the LLM
    # An arranged zone's mark: the one prop that shows it is there, set at its middle or the
    # middle of its bottom row. Its other pieces go around it, in order.
    mark: PropKind | None = None
    mark_at: Literal["center", "bottom"] = "center"
    pieces: list[ZonePiece] = []
    paved: bool = False  # the cells it covers are paved, in the kit's paving

    @model_validator(mode="after")
    def check_mark(self) -> Self:
        if (self.fill == "arrange") != (self.mark is not None):
            raise ValueError("an arranged zone, and only one, has a mark")
        if self.pieces and self.fill != "arrange":
            raise ValueError(f"a {self.fill} zone has no pieces")
        if self.shape != "box" and self.fill in ("house", "pen"):
            raise ValueError(f"a {self.fill} zone is shaped as its building is")
        if self.paved and self.fill in ("house", "pen", "tilled"):
            raise ValueError(f"a {self.fill} zone has ground of its own")
        if (self.smallest is None) != (self.largest is None):
            raise ValueError("a sized zone has both a smallest and a largest size")
        if self.smallest and self.largest:
            if self.fill in ("house", "pen"):
                raise ValueError(f"a {self.fill} zone is sized as its building is")
            bounds = zip(self.smallest, self.size, self.largest, strict=True)
            if not all(a <= b <= c for a, b, c in bounds):
                raise ValueError(f"size {list(self.size)} is outside its smallest and largest")
        return self

    def fits(self, width: int, height: int) -> bool:
        """Whether the editor may place it at this size: its own, or one it may be sized to."""
        if (width, height) == self.size:
            return True
        if self.smallest is None or self.largest is None:
            return False
        bounds = zip(self.smallest, (width, height), self.largest, strict=True)
        return all(a <= n <= b for a, n, b in bounds)

    def kinds(self) -> list[str]:
        """Every prop kind this zone lays out, its mark first."""
        return [*([self.mark] if self.mark else []), *(k for p in self.pieces for k in p.kinds)]


class ThemeKit(BaseModel):
    description: str = Field(min_length=1)  # shown to the LLM to choose a kit
    floor: str
    floor_shadow_top: str | None = None  # floor row under a two-row top wall
    # Outdoor kits draw the map's ground instead of the floor: grass, picked per cell from this
    # list (repeat a name to weight it), and dirt.
    grass: list[str] = []
    dirt: str | None = None
    paving: str | None = None  # the ground of a paved zone's cells
    # Dirt pieces with grass along their edges, picked from which neighbors are grass.
    dirt_edges: dict[DirtPiece, str] = {}
    # Wall pieces for a map whose boundary is forest: trees, drawn by the same rules as walls.
    forest: dict[WallPiece, str] = {}
    # Pieces to draw houses with. Without them a house draws as the kit's bottom wall.
    house: dict[HousePiece, str] = {}
    # Tilled row pieces for farm plots, which draw as dirt without them, and each crop's tiles
    # from its first growth stage to its last. A crop without tiles isn't drawn.
    tilled: dict[TilledPiece, str] = {}
    crops: dict[CropPlant, list[str]] = {}
    # A pen's fence is the kit's walls, with these posts by its gate; without them its edge
    # runs up to the gate. An animal without a tile isn't drawn.
    gate_posts: dict[GatePost, str] = {}
    animals: dict[AnimalKind, str] = {}
    # Scattered decor; the generator places only the kinds a kit has tiles for. Decor blocks
    # where its entry does, and is picked as often as its weight, 1 if it has none.
    decor: dict[DecorKind, str] = {}
    decor_weights: dict[DecorKind, Annotated[int, Field(ge=1)]] = {}
    # Furniture and scenery that may cover several cells: its tile's footprint is how many, from
    # the prop's top-left cell, and it blocks where its entry does.
    props: dict[PropKind, str] = {}
    # The areas the generator lays a scene out in, which the interview offers for this kit.
    zones: dict[ZoneKind, ZoneEntry] = {}
    walls: dict[WallPiece, str]
    face_end_left: str | None = None  # ends of the lower row of a two-row top wall
    face_end_right: str | None = None
    # The lower row of a two-row top wall under an inner corner, framed on the side the room is
    # on. Without them it is the plain top wall face.
    inner_face_left: str | None = None
    inner_face_right: str | None = None
    doors: dict[Side, str]
    # Each object kind maps to one or more catalog tile names (visual variants, picked per cell).
    objects: dict[ObjectKind, list[str]]

    @field_validator("walls")
    @classmethod
    def check_walls(cls, walls: dict[WallPiece, str]) -> dict[WallPiece, str]:
        return _require_all(walls, get_args(WallPiece), "wall piece")

    @field_validator("dirt_edges")
    @classmethod
    def check_dirt_edges(cls, edges: dict[DirtPiece, str]) -> dict[DirtPiece, str]:
        return _require_all(edges, get_args(DirtPiece), "dirt piece") if edges else edges

    @field_validator("forest")
    @classmethod
    def check_forest(cls, forest: dict[WallPiece, str]) -> dict[WallPiece, str]:
        return _require_all(forest, get_args(WallPiece), "forest piece") if forest else forest

    @field_validator("house")
    @classmethod
    def check_house(cls, house: dict[HousePiece, str]) -> dict[HousePiece, str]:
        return _require_all(house, get_args(HousePiece), "house piece") if house else house

    @field_validator("tilled")
    @classmethod
    def check_tilled(cls, tilled: dict[TilledPiece, str]) -> dict[TilledPiece, str]:
        return _require_all(tilled, get_args(TilledPiece), "tilled piece") if tilled else tilled

    @field_validator("gate_posts")
    @classmethod
    def check_gate_posts(cls, posts: dict[GatePost, str]) -> dict[GatePost, str]:
        return _require_all(posts, get_args(GatePost), "gate post") if posts else posts

    @field_validator("crops")
    @classmethod
    def check_crops(cls, crops: dict[CropPlant, list[str]]) -> dict[CropPlant, list[str]]:
        for plant, stages in crops.items():
            if len(stages) != CROP_STAGES:
                raise ValueError(f"{plant} needs {CROP_STAGES} growth stages, not {len(stages)}")
        return crops

    @property
    def zone_kinds(self) -> list[ZoneKind]:
        """The zones this kit fills in. Others still take up room, but draw as plain ground."""
        return list(self.zones)

    @model_validator(mode="after")
    def check_zone_pieces(self) -> Self:
        for kind, zone in self.zones.items():
            if not getattr(self, FILL_PIECES[zone.fill]):
                raise ValueError(
                    f"zone {kind} fills in as {zone.fill}, but the kit has no "
                    f"{FILL_PIECES[zone.fill]}"
                )
            if zone.paved and not self.paving:
                raise ValueError(f"zone {kind} is paved, but the kit has no paving")
            for name in zone.kinds():
                if name not in self.props:
                    raise ValueError(f"zone {kind} lays out {name}, but the kit has no such prop")
        # A zone is counted by its mark, so no other zone may lay one out.
        for kind, zone in self.zones.items():
            for other, entry in self.zones.items():
                if zone.mark and other != kind and zone.mark in entry.kinds():
                    raise ValueError(f"zone {other} lays out {zone.mark}, zone {kind}'s mark")
            if zone.mark in (k for p in zone.pieces for k in p.kinds):
                raise ValueError(f"zone {kind} lays out its mark {zone.mark} as a piece too")
        return self

    @model_validator(mode="after")
    def check_decor_roles(self) -> Self:
        for kind in self.decor_weights:
            if kind not in self.decor:
                raise ValueError(f"{kind} has a weight, but no decor tile")
        return self

    @field_validator("doors")
    @classmethod
    def check_doors(cls, doors: dict[Side, str]) -> dict[Side, str]:
        return _require_all(doors, get_args(Side), "door side")

    @field_validator("objects", mode="before")
    @classmethod
    def normalize_objects(cls, objects: object) -> object:
        if not isinstance(objects, dict):
            return objects
        return {k: [v] if isinstance(v, str) else v for k, v in objects.items()}

    @field_validator("objects")
    @classmethod
    def check_objects(cls, objects: dict[ObjectKind, list[str]]) -> dict[ObjectKind, list[str]]:
        _require_all(objects, CORE_OBJECTS, "object kind")
        for kind, names in objects.items():
            if not names:
                raise ValueError(f"object kind {kind} needs at least one tile")
        return objects

    def bounded(self, boundary: Boundary) -> "ThemeKit":
        """The kit as a map's edge draws with it. A forest, in a kit with forest pieces, draws
        them in place of the walls, with no door pieces, so a door leaves a gap."""
        if boundary != "forest" or not self.forest:
            return self
        return self.model_copy(
            update={
                "walls": self.forest,
                "doors": {},
                "floor_shadow_top": None,
                "face_end_left": None,
                "face_end_right": None,
                "inner_face_left": None,
                "inner_face_right": None,
            }
        )

    def slots(self) -> list[tuple[str, Kind | None]]:
        """Every catalog entry this kit uses, with the kind its slot needs. Decor and props need
        none: each is an object if it blocks, and decor if not."""
        slots: list[tuple[str | None, Kind | None]] = [
            (self.floor, "floor"),
            (self.floor_shadow_top, "floor"),
            *((name, "floor") for name in self.grass),
            (self.dirt, "floor"),
            *((name, "floor") for name in self.dirt_edges.values()),
            (self.face_end_left, "wall"),
            (self.face_end_right, "wall"),
            (self.inner_face_left, "wall"),
            (self.inner_face_right, "wall"),
            *((name, "wall") for name in self.walls.values()),
            *((name, None) for name in self.forest.values()),  # trees: objects or walls
            *((name, "door") for name in self.doors.values()),
            *((name, "door" if piece == "door" else "wall") for piece, name in self.house.items()),
            *((name, "floor") for name in self.tilled.values()),
            *((name, "decor") for stages in self.crops.values() for name in stages),
            *((name, "wall") for name in self.gate_posts.values()),
            *((name, "character") for name in self.animals.values()),
            *((name, None) for name in self.decor.values()),
            *((name, None) for name in self.props.values()),
            *(
                (name, OBJECT_TILE_KINDS[kind])
                for kind, names in self.objects.items()
                for name in names
            ),
        ]
        return [(name, kind) for name, kind in slots if name is not None]


class Tileset(BaseModel):
    catalog: Catalog
    kits: dict[str, ThemeKit]

    @model_validator(mode="after")
    def check_kits(self) -> Self:
        entries = {e.name: e for e in self.catalog.entries}
        fills: dict[str, ZoneFill] = {}
        for theme, kit in self.kits.items():
            # So a spec's zone means the same in any kit, which may fill in another kit's zone.
            for kind, zone in kit.zones.items():
                if fills.setdefault(kind, zone.fill) != zone.fill:
                    raise ValueError(
                        f"{theme} kit: zone {kind} fills in as {zone.fill}, but as "
                        f"{fills[kind]} in another kit"
                    )
            for name, kind in kit.slots():
                if name not in entries:
                    raise ValueError(f"{theme} kit: no catalog entry named {name}")
                if entries[name].confidence != "high":
                    raise ValueError(f"{theme} kit: {name} has not been reviewed")
                # A tile that blocks is an object, and one that doesn't is decor, or an item
                # lying on the floor.
                blocks = entries[name].blocking
                wants = [kind] if kind else ["object"] if blocks else ["decor", "item"]
                if entries[name].kind not in wants:
                    raise ValueError(
                        f"{theme} kit: {name} is {entries[name].kind}, not {' or '.join(wants)}"
                    )
            # A MapObject fills one cell, so a larger tile would cover cells that look free. Only
            # props cover as many cells as their tiles do.
            crops = [(plant, name) for plant, stages in kit.crops.items() for name in stages]
            obj_tiles = [(kind, name) for kind, names in kit.objects.items() for name in names]
            pieces = (
                *obj_tiles,
                *kit.house.items(),
                *kit.tilled.items(),
                *crops,
                *kit.gate_posts.items(),
                *kit.animals.items(),
                *kit.decor.items(),
            )
            for kind, name in pieces:
                if entries[name].footprint != (1, 1):
                    raise ValueError(f"{theme} kit: {kind} tile {name} must fill one cell")
            # Decor drawn with a wall's tile can't be told from the wall.
            walls = set(_wall_names(kit))
            for kind, name in kit.decor.items():
                if name in walls:
                    raise ValueError(f"{theme} kit: decor {kind} uses {name}, which is a wall")
            _check_blocking(theme, kit, entries)
        return self

    def zone(self, kit_name: str, kind: str, recipes: Sequence[Recipe] = ()) -> ZoneEntry:
        """How a zone kind fills in, and its size: as one of the spec's `recipes` has it, as this
        kit lists it, or else as the first kit that lists it does."""
        for recipe in recipes:
            if recipe.name == kind:
                return ZoneEntry(
                    fill="arrange",
                    size=recipe.size,
                    about=recipe.about,
                    mark=recipe.mark,
                    pieces=recipe.pieces,
                )
        for kit in (self.kits[kit_name], *self.kits.values()):
            if kind in kit.zones:
                return kit.zones[kind]
        raise KeyError(kind)

    def blocking_decor(self, kit_name: str) -> frozenset[str]:
        """The decor kinds that block movement in this kit."""
        entries = {e.name: e for e in self.catalog.entries}
        return frozenset(
            k for k, name in self.kits[kit_name].decor.items() if entries[name].blocking
        )

    def prop_sizes(self, kit_name: str) -> dict[str, tuple[int, int]]:
        """The width and height, in cells, of each prop kind this kit has a tile for."""
        entries = {e.name: e for e in self.catalog.entries}
        return {k: entries[name].footprint for k, name in self.kits[kit_name].props.items()}

    def blocking_props(self, kit_name: str) -> frozenset[str]:
        """The prop kinds that block movement in this kit, on every cell they cover."""
        entries = {e.name: e for e in self.catalog.entries}
        return frozenset(
            k for k, name in self.kits[kit_name].props.items() if entries[name].blocking
        )

    def blocking_tiles(self, kit_name: str) -> list[int]:
        """The sheet ids that block movement where this kit draws them, in order."""
        entries = {e.name: e for e in self.catalog.entries}
        return sorted(_tile_use(self.kits[kit_name], entries)[0])


def _tile_use(kit: ThemeKit, entries: dict[str, TileEntry]) -> tuple[set[int], set[int]]:
    """The sheet ids this kit draws where a player can't walk, and where one can. Walls block. So
    do an opening's ends, which stand where wall cells are; its middle is the way through.
    Entries share tiles, so this follows how the kit uses each one, not every entry that has it.
    """

    def tiles(name: str) -> list[int]:
        return entries[name].parts or [entries[name].id]

    blocking: set[int] = set()
    walkable: set[int] = set()
    for name in _wall_names(kit):
        if name:
            blocking.update(tiles(name))
    for name in (*_ground_names(kit), *_crop_names(kit), *kit.animals.values()):
        if name:
            walkable.update(tiles(name))
    for name in kit.doors.values():
        parts = tiles(name)
        middle = len(parts) // 2  # The part drawn on the door's own cell.
        walkable.add(parts[middle])
        blocking.update(part for i, part in enumerate(parts) if i != middle)
    obj_names = (name for names in kit.objects.values() for name in names)
    for name in (*obj_names, *kit.decor.values(), *kit.props.values()):
        (blocking if entries[name].blocking else walkable).update(tiles(name))
    for piece, name in kit.house.items():  # A house blocks, except at its door.
        (walkable if piece == "door" else blocking).update(tiles(name))
    return blocking, walkable


def _check_blocking(theme: str, kit: ThemeKit, entries: dict[str, TileEntry]) -> None:
    """The catalog's `blocking` must match how the kit uses each entry, and how the generator
    and validator treat each object. A tile can't both block and be walked on in one kit, since
    the export gives each tile one `blocking` property."""
    walls = _wall_names(kit)
    open_ground = (
        *_ground_names(kit),
        *_crop_names(kit),
        *kit.animals.values(),
        *kit.doors.values(),
    )
    for names, blocks, role in (
        (walls, True, "wall"),
        (open_ground, False, "floor or door"),
    ):
        for name in names:
            if name and entries[name].blocking != blocks:
                raise ValueError(f"{theme} kit: {name} is a {role}, so blocking must be {blocks}")
    for piece, name in kit.house.items():
        if entries[name].blocking != (piece != "door"):
            raise ValueError(
                f"{theme} kit: house {piece} {name} must have blocking {piece != 'door'}"
            )
    for kind, names in kit.objects.items():
        blocks = kind in BLOCKING_KINDS
        for name in names:
            if entries[name].blocking != blocks:
                raise ValueError(f"{theme} kit: {kind} tile {name} must have blocking {blocks}")
    blocking, walkable = _tile_use(kit, entries)
    if both := blocking & walkable:
        raise ValueError(f"{theme} kit: tiles {sorted(both)} both block and can be walked on")


def _ground_names(kit: ThemeKit) -> tuple[str | None, ...]:
    """The floor and ground pieces a kit draws, all walked on."""
    names = (kit.floor, kit.floor_shadow_top, *kit.grass, kit.dirt, kit.paving)
    names = (*names, *kit.dirt_edges.values())
    return (*names, *kit.tilled.values())


def _wall_names(kit: ThemeKit) -> tuple[str | None, ...]:
    """The pieces a kit draws that block: walls, forest, and fence posts."""
    walls = (*kit.walls.values(), *kit.forest.values(), *kit.gate_posts.values())
    return (
        *walls,
        kit.face_end_left,
        kit.face_end_right,
        kit.inner_face_left,
        kit.inner_face_right,
    )


def _crop_names(kit: ThemeKit) -> list[str]:
    return [name for stages in kit.crops.values() for name in stages]


def _require_all[T, V](found: dict[T, V], wanted: Any, label: str) -> dict[T, V]:
    missing = [str(item) for item in wanted if item not in found]
    if missing:
        raise ValueError(f"missing {label}: {', '.join(missing)}")
    return found


def cell_hash(x: int, y: int) -> int:
    """A well-mixed deterministic integer for a cell, with no RNG state."""
    h = (x * 0x9E3779B1 ^ y * 0x85EBCA77) & 0xFFFFFFFF
    h = ((h ^ (h >> 16)) * 0x85EBCA6B) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 0xC2B2AE35) & 0xFFFFFFFF
    return h ^ (h >> 16)


@lru_cache
def load_tileset() -> Tileset:
    catalog = yaml.safe_load((ASSETS / "catalog.yaml").read_text(encoding="utf-8"))
    return Tileset(catalog=catalog, kits=read_kits())
