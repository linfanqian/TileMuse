"""Map -> violations. Gameplay rules only; spec schema validation lives in spec.py.

Hard rules make the map unplayable, so their violations are `blocking`: required objects are
present, and every door, house door, and object can be reached (an object inside a wall
can't be). The spec's counts and spacing rules (`door_count`, `extra_object`, `extra_zone`,
`max_density`, `min_distance`) are not, since fixing them may take several edits, like moving
a door.
"""

from collections import Counter, defaultdict
from collections.abc import Callable
from itertools import combinations, product

from app.models import GameMap, MapObject, Tile, Violation
from app.spec import MapSpec, MaxDensityRule, MinDistanceRule, ObjectKind, density
from app.tileset import load_tileset
from app.walkable import (
    BLOCKING_KINDS,
    Cell,
    building_walls,
    decor_blocks,
    exits,
    farm_plots,
    interior,
    neighbors,
    prop_cells,
    reachable,
    shown_decor,
)

Rule = Callable[[GameMap, MapSpec], list[Violation]]


def _on_wall(game_map: GameMap, obj: MapObject, walls: set[Cell]) -> bool:
    """On a wall tile, or in `walls`, the buildings' walls."""
    return game_map.tiles[obj.y][obj.x] == Tile.WALL or (obj.x, obj.y) in walls


def _blocked(game_map: GameMap, spec: MapSpec) -> set[Cell]:
    """Cells walls and doors aside that a player can't step on: blocking objects, buildings,
    blocking decor, and every cell of a blocking prop."""
    tileset = load_tileset()
    sizes = tileset.prop_sizes(spec.kit)
    objects = {(o.x, o.y) for o in game_map.objects if o.kind in BLOCKING_KINDS}
    props = [p for p in game_map.props if p.kind in tileset.blocking_props(spec.kit)]
    return (
        objects
        | building_walls(game_map.buildings)
        | decor_blocks(game_map, tileset.blocking_decor(spec.kit), sizes)
        | prop_cells(props, sizes)
    )


def _off_map(game_map: GameMap, obj: MapObject) -> bool:
    return game_map.tiles[obj.y][obj.x] == Tile.VOID


def _missing_objects(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    found = Counter(o.kind for o in game_map.objects)
    return [
        Violation(
            code="missing_object",
            details={"kind": req.kind.value, "expected": req.count, "found": found[req.kind]},
            blocking=True,
        )
        for req in spec.objects
        if found[req.kind] < req.count
    ]


def _extra_objects(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    """Kinds the spec lists that the map has more of than it asks for."""
    found = Counter(o.kind for o in game_map.objects)
    return [
        Violation(
            code="extra_object",
            details={"kind": req.kind.value, "expected": req.count, "found": found[req.kind]},
        )
        for req in spec.objects
        if found[req.kind] > req.count
    ]


def _door_count(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    found = len(exits(game_map.tiles))
    if found == spec.doors:
        return []
    return [Violation(code="door_count", details={"expected": spec.doors, "found": found})]


def _objects_on_walls(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    walls = building_walls(game_map.buildings)
    return [
        Violation(code="object_on_wall", x=o.x, y=o.y, details={"kind": o.kind}, blocking=True)
        for o in game_map.objects
        if _on_wall(game_map, o, walls)
    ]


def _objects_off_map(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    return [
        Violation(code="object_off_map", x=o.x, y=o.y, details={"kind": o.kind}, blocking=True)
        for o in game_map.objects
        if _off_map(game_map, o)
    ]


def _main_area(
    tiles: list[list[Tile]], blocked: set[Cell], starts: list[Cell], doors: set[Cell]
) -> set[Cell]:
    """The walkable area, from one of `starts`, that reaches the most doors, then the most cells.
    Ties go to the earlier start. An area of only door tiles leads into no room, so it is skipped.
    Empty if no start has a usable area."""
    best: set[Cell] = set()
    seen: set[Cell] = set()
    for start in starts:
        if start in seen:
            continue
        area = reachable(tiles, blocked, start)
        seen |= area
        if area <= doors:
            continue
        if (len(doors & area), len(area)) > (len(doors & best), len(best)):
            best = area
    return best


def _player_area(game_map: GameMap, spec: MapSpec) -> set[Cell]:
    """Where the player can walk: the area that reaches the most doors, starting from a spawn,
    or from a door if no spawn can be stood on. Empty if there is nowhere to start."""
    doors = exits(game_map.tiles)
    blocked = _blocked(game_map, spec)
    spawns = [(o.x, o.y) for o in game_map.objects if o.kind == ObjectKind.PLAYER_SPAWN]
    return _main_area(game_map.tiles, blocked, spawns, set(doors)) or _main_area(
        game_map.tiles, blocked, doors, set(doors)
    )


def _unreachable(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    """Doors and objects the player can't walk to, in _player_area. A chest blocks movement, so
    it counts as reachable when the player can stand next to it. Objects on walls or off the map
    are left to _objects_on_walls and _objects_off_map."""
    doors = exits(game_map.tiles)
    blocked = _blocked(game_map, spec)
    spawns = [(o.x, o.y) for o in game_map.objects if o.kind == ObjectKind.PLAYER_SPAWN]
    walkable = _player_area(game_map, spec)
    if not walkable:
        # Nowhere to start from, so objects can't be judged. Every door is blocked or leads into
        # no room, so each is reported, with any spawn under a blocking object. Spawns on walls
        # and missing doors have their own rules.
        return [Violation(code="door_unreachable", x=x, y=y, blocking=True) for x, y in doors] + [
            Violation(
                code="object_unreachable",
                x=x,
                y=y,
                details={"kind": "player_spawn"},
                blocking=True,
            )
            for x, y in spawns
            if (x, y) in blocked
        ]
    violations = [
        Violation(code="door_unreachable", x=x, y=y, blocking=True)
        for x, y in doors
        if (x, y) not in walkable
    ]
    walls = building_walls(game_map.buildings)
    for obj in game_map.objects:
        if _on_wall(game_map, obj, walls) or _off_map(game_map, obj):
            continue
        if obj.kind == ObjectKind.CHEST:
            cut_off = walkable.isdisjoint(neighbors((obj.x, obj.y)))
        else:
            cut_off = obj.kind not in BLOCKING_KINDS and (obj.x, obj.y) not in walkable
        if cut_off:
            violations.append(
                Violation(
                    code="object_unreachable",
                    x=obj.x,
                    y=obj.y,
                    details={"kind": obj.kind},
                    blocking=True,
                )
            )
    return violations


def _on_floor(game_map: GameMap, x: int, y: int) -> bool:
    return (
        0 <= y < game_map.height
        and 0 <= x < game_map.width
        and (game_map.tiles[y][x] == Tile.FLOOR)
    )


def _zone_spots(game_map: GameMap, spec: MapSpec, kind: str) -> list[set[Cell]]:
    """What stands for each zone of a kind, as the cells of each one: a house or pen's building,
    a landmark, a plot of tilled cells and crops, or an arranged zone's mark. A grove leaves
    only trees, so it has none."""
    zone = load_tileset().zone(spec.kit, kind)
    if zone.fill == "arrange":
        # As with a landmark, a mark under a wall, door, or void, or off the map, doesn't show.
        sizes = load_tileset().prop_sizes(spec.kit)
        marks = [prop_cells([p], sizes) for p in game_map.props if p.kind == zone.mark]
        return [m for m in marks if all(_on_floor(game_map, x, y) for x, y in m)]
    return _fill_spots(game_map, spec)[zone.fill]


def _fill_spots(game_map: GameMap, spec: MapSpec) -> dict[str, list[set[Cell]]]:
    spots: dict[str, list[set[Cell]]] = defaultdict(list)
    for b in game_map.buildings:
        spots[b.kind].append(
            {(b.x + dx, b.y + dy) for dy in range(b.height) for dx in range(b.width)}
        )
    landmarks = load_tileset().kits[spec.kit].landmarks
    for d in shown_decor(game_map, load_tileset().prop_sizes(spec.kit)):
        if d.kind in landmarks:
            spots["landmark"].append({(d.x, d.y)})
    spots["tilled"] = farm_plots(game_map)
    return spots


def _fill(spec: MapSpec, kind: str) -> str:
    """How a zone of this kind fills in, in the spec's kit."""
    return load_tileset().zone(spec.kit, kind).fill


def _missing_zones(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    """The spec's zones the map has too few of, counted by what stands for them. A grove is
    only trees, which the generator plants, so it is never missing."""
    return [
        Violation(
            code="missing_zone",
            details={"kind": req.kind, "expected": req.count, "found": len(spots)},
        )
        for req in spec.zones
        if _fill(spec, req.kind) != "grove"
        for spots in [_zone_spots(game_map, spec, req.kind)]
        if len(spots) < req.count
    ]


def _extra_zones(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    """The spec's zones the map has more of than it asks for, counted as for missing ones."""
    return [
        Violation(
            code="extra_zone",
            details={"kind": req.kind, "expected": req.count, "found": len(spots)},
        )
        for req in spec.zones
        if _fill(spec, req.kind) != "grove"
        for spots in [_zone_spots(game_map, spec, req.kind)]
        if len(spots) > req.count
    ]


def _zones_unreachable(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    """Landmarks, tilled plots, and marks of zones the spec asks for that the player can't walk
    onto or stand next to, at their first cell. A house or pen is reachable by its door, which
    _house_doors_unreachable checks."""
    fills = ("landmark", "tilled", "arrange")
    kinds = {req.kind for req in spec.zones if _fill(spec, req.kind) in fills}
    zones = [(kind, cells) for kind in sorted(kinds) for cells in _zone_spots(game_map, spec, kind)]
    if not zones:
        return []
    walkable = _player_area(game_map, spec)
    violations = []
    for kind, cells in zones:
        near = cells.union(*(neighbors(cell) for cell in cells))
        if walkable.isdisjoint(near):
            x, y = min(cells, key=lambda c: (c[1], c[0]))
            violations.append(
                Violation(
                    code="zone_unreachable",
                    x=x,
                    y=y,
                    details={"kind": kind},
                    blocking=True,
                )
            )
    return violations


def _house_doors_unreachable(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    """Buildings whose door the player can't walk to."""
    if not game_map.buildings:
        return []
    walkable = _player_area(game_map, spec)
    return [
        Violation(code="house_door_unreachable", x=x, y=y, details={"kind": b.kind}, blocking=True)
        for b in game_map.buildings
        for x, y in [b.door_cell()]
        if (x, y) not in walkable
    ]


def _max_density(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    """Counts each object, and each cell a prop covers."""
    sizes = load_tileset().prop_sizes(spec.kit)
    objects = len(game_map.objects) + len(prop_cells(game_map.props, sizes))
    # The density itself stays out of details: it is infinite for a map with no interior, and
    # JSON has no infinity.
    filled = density(objects, interior(game_map.tiles))
    return [
        Violation(code="max_density", details={"objects": objects, "max": rule.max})
        for rule in spec.rules
        if isinstance(rule, MaxDensityRule) and filled > rule.max
    ]


def _min_distance(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    """One violation for each pair of objects that is too close, at the one listed first."""
    objects = game_map.objects
    by_kind: defaultdict[str, list[int]] = defaultdict(list)
    for i, obj in enumerate(objects):
        by_kind[obj.kind].append(i)
    violations = []
    for rule in spec.rules:
        if not isinstance(rule, MinDistanceRule):
            continue
        a, b = by_kind[rule.a], by_kind[rule.b]
        pairs = combinations(a, 2) if rule.a == rule.b else (sorted(p) for p in product(a, b))
        for i, j in sorted(pairs):
            one, other = objects[i], objects[j]
            distance = abs(one.x - other.x) + abs(one.y - other.y)
            if distance < rule.tiles:
                violations.append(
                    Violation(
                        code="min_distance",
                        x=one.x,
                        y=one.y,
                        details={
                            "kind": one.kind,
                            "other": other.kind,
                            "other_x": other.x,
                            "other_y": other.y,
                            "distance": distance,
                            "tiles": rule.tiles,
                        },
                    )
                )
    return violations


# Add a rule here, a template for each code it emits in explainer.TEMPLATES,
# and a passing-map and violating-map test.
RULES: list[Rule] = [
    _missing_objects,
    _extra_objects,
    _door_count,
    _objects_on_walls,
    _objects_off_map,
    _unreachable,
    _missing_zones,
    _extra_zones,
    _zones_unreachable,
    _house_doors_unreachable,
    _max_density,
    _min_distance,
]


def validate(game_map: GameMap, spec: MapSpec) -> list[Violation]:
    return [v for rule in RULES for v in rule(game_map, spec)]
