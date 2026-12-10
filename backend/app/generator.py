"""Spec -> map. Deterministic: all randomness comes from the rng argument.

Every map has a one-row top wall. A kit with a taller wall adds the rest when it is drawn, so the
spec's interior stays true for every kit.

An organic spec tries several seeded outlines (see outline.py), with doors on their straight runs
of wall, and keeps the layout with the fewest misses.

Each layout starts with a network: connected cells that join every door, spawn, and chest.
Other blocking objects stay off it, so they can't cut the player off.

A spec with decor gets it scattered over the open grass last, in clusters, thickest by the map's
edge and thinnest by the paths. Blocking decor never cuts off a cell the player could reach, and
nor do the props an arranged zone lays out.
"""

import heapq
from collections import deque
from collections.abc import Callable, Iterable
from random import Random
from typing import get_args

from app.models import (
    BUILDING_SIZES,
    CROP_STAGES,
    Animal,
    AnimalKind,
    Building,
    Crop,
    CropPlant,
    Decor,
    GameMap,
    Ground,
    MapObject,
    MapZone,
    Prop,
    Tile,
    Zone,
)
from app.outline import organic
from app.spec import (
    DecorDensity,
    MapSpec,
    MaxDensityRule,
    MinDistanceRule,
    ObjectKind,
    density,
    doors_on_wall,
)
from app.tileset import ZoneEntry, ZonePiece, ZoneShape, load_tileset
from app.walkable import (
    BLOCKING_KINDS,
    FARM_GAP,
    Cell,
    building_walls,
    interior,
    neighbors,
    outside_sides,
    prop_cells,
    reachable,
)

ATTEMPTS = 20  # Layouts to try before keeping the one with the fewest misses.
CANDIDATES = 100  # Cells to compare for each object, once one fits. Bounds the time.
# Distance rules may be impossible to meet, so retry those misses only while
# (tries * objects^2) stays below this. Walkable misses always get every attempt.
RULE_RETRY_LIMIT = 200_000
PATH_PATCH = 5  # Cells between the seeded path costs, which blend in between.
DIAGONAL = 1.5  # A diagonal step costs this much more than a straight one.
# A house's width is seeded between its smallest and largest, and no wider than its zone.
HOUSE_SMALLEST, HOUSE_LARGEST = BUILDING_SIZES["house"]
PEN_SMALLEST = BUILDING_SIZES["pen"][0]
CROP_CHANCE = 0.85  # How often a tilled cell has a crop on it.
PEN_ANIMALS = 4  # The most animals in a pen, and no more than one a yard cell.
OUTLINE_TRIES = 5  # Organic outlines to try per layout, keeping the one with the fewest misses.
DECOR_CHANCE: dict[DecorDensity, float] = {"none": 0, "sparse": 0.04, "normal": 0.08, "lush": 0.15}
DECOR_PATCH = 4  # Cells between the seeded decor clumps, which blend in between.
EDGE_REACH = 4  # Decor thickens over this many cells toward the map's edge.
PATH_CLEAR = 3  # Decor thins over this many cells toward a path.
GROVE_CHANCE = 0.5  # How often a grove cell grows something.


def generate(spec: MapSpec, rng: Random) -> GameMap:
    return _generate(spec, rng)[0]


def _generate(spec: MapSpec, rng: Random) -> tuple[GameMap, list[Zone]]:
    """The map, and the zones it was laid out in."""
    total = sum(o.count for o in spec.objects)
    best, best_zones, best_misses = _layout(spec, rng)
    for attempt in range(2, ATTEMPTS + 1):
        if not any(best_misses):
            break
        if best_misses[:4] == (0, 0, 0, 0) and attempt * total**2 > RULE_RETRY_LIMIT:
            break
        game_map, zones, misses = _layout(spec, rng)
        if misses < best_misses:
            best, best_zones, best_misses = game_map, zones, misses
    decorated = best.model_copy(update={"decor": _decorate(spec, rng, best, best_zones)})
    return _zoned(spec, decorated, best_zones), best_zones


def _zoned(spec: MapSpec, game_map: GameMap, zones: list[Zone]) -> GameMap:
    """The map with the zones it filled in, and what lies within each one's cells in it. A house
    or pen covers its building, and the rest the cells of their box their shape covers. A zone
    whose fill left nothing there is dropped: a house or pen with no building, an arranged zone
    with no mark, a plot with no tilled cell. Its reach is the cells
    its fill put the player's goal on, then the cells beside them; a building's door is checked
    on its own, and a grove has none."""
    tileset = load_tileset()
    sizes = tileset.prop_sizes(spec.kit)
    tilled = {
        (x, y)
        for y, row in enumerate(game_map.ground or [])
        for x, g in enumerate(row)
        if g == Ground.TILLED
    }
    kept: list[MapZone] = []
    for zone in zones:
        entry = tileset.zone(spec.kit, zone.kind, spec.recipes)
        rect = set(_shaped(spec, zone))
        if entry.fill in ("house", "pen"):
            home = next((b for b in game_map.buildings if set(_cells(b)) <= rect), None)
            if home:
                kept.append(MapZone(kind=zone.kind, cells=_cells(home)))
            continue
        spot = (
            next(
                (c for p in game_map.props if p.kind == entry.mark
                 for c in [prop_cells([p], sizes)] if c <= rect),
                set(),
            )
            if entry.fill == "arrange"
            else tilled & rect
            if entry.fill == "tilled"
            else set()
        )  # fmt: skip
        if not spot and entry.fill != "grove":
            continue
        beside = {n for c in spot for n in neighbors(c)} - spot
        reach = [*sorted(spot, key=_reading), *sorted(beside, key=_reading)]
        kept.append(MapZone(kind=zone.kind, cells=sorted(rect, key=_reading), reach=reach))
    covers = {c: i for i, z in enumerate(kept) for c in z.cells}

    def zone_of(cells: Iterable[Cell]) -> int | None:
        found = {covers.get(c) for c in cells}
        return found.pop() if len(found) == 1 else None

    def join[T: (MapObject, Building, Animal, Crop, Decor, Prop)](
        things: list[T], cells: Callable[[T], Iterable[Cell]]
    ) -> list[T]:
        return [t.model_copy(update={"zone": zone_of(cells(t))}) for t in things]

    def one(t: MapObject | Animal | Crop | Decor) -> list[Cell]:
        return [(t.x, t.y)]

    return game_map.model_copy(
        update={
            "objects": join(game_map.objects, one),
            "buildings": join(game_map.buildings, _cells),
            "animals": join(game_map.animals, one),
            "crops": join(game_map.crops, one),
            "decor": join(game_map.decor, one),
            "props": join(game_map.props, lambda p: prop_cells([p], sizes)),
            "zones": kept,
        }
    )


def _reading(cell: Cell) -> tuple[int, int]:
    """A cell's place in reading order: top row first, then left to right."""
    return cell[1], cell[0]


Layout = tuple[GameMap, list[Zone], tuple[int, int, int, int, int, int]]


def _layout(spec: MapSpec, rng: Random) -> Layout:
    """One map, the zones it was laid out in, and its misses: missing doors, whether the outline
    missed the room or density cap, objects the player can't reach, zones with no room, doors and
    zones with no dirt path, then distance rule breaks. An organic spec tries up to OUTLINE_TRIES
    organic outlines and keeps the layout with the fewest misses, stopping early at zero misses."""
    if spec.shape != "organic":
        return _furnish(spec, rng, *_rectangle(spec, rng))
    best: Layout | None = None
    unfit: list[tuple[list[list[Tile]], list[Cell]]] = []
    for _ in range(OUTLINE_TRIES):
        picked = _organic_outline(spec, rng)
        if picked is None:
            continue
        tiles, doors, fits = picked
        if not fits:
            unfit.append((tiles, doors))
            continue
        layout = _furnish(spec, rng, tiles, doors)
        if best is None or layout[2] < best[2]:
            best = layout
        if not any(best[2]):
            return best
    if best is not None:
        return best
    while not unfit:
        picked = _organic_outline(spec, rng)
        if picked is not None:
            unfit.append((picked[0], picked[1]))
    most_doors = max(len(doors) for _, doors in unfit)
    for tiles, doors in unfit:
        if len(doors) < most_doors:
            continue
        layout = _furnish(spec, rng, tiles, doors, fits=False)
        if best is None or layout[2] < best[2]:
            best = layout
    assert best is not None
    return best


def _decorate(spec: MapSpec, rng: Random, game_map: GameMap, zones: list[Zone]) -> list[Decor]:
    """Decor on the open grass: off paths, farm rows, objects, buildings, and zones but groves,
    which fill with trees and bushes whatever the density. How
    often a cell gets any follows seeded clumps, rises toward the map's edge, and falls toward
    paths. Blocking decor
    keeps off the cells around zones, objects, doors, and building fronts, and is then cleared
    from wherever it cut off a cell the player could reach."""
    tileset = load_tileset()
    kit = tileset.kits[spec.kit]
    if not kit.decor:
        return []
    blocking = tileset.blocking_decor(spec.kit)
    tiles, ground = game_map.tiles, game_map.ground
    w, h = game_map.width, game_map.height
    floor = {(x, y) for y in range(h) for x in range(w) if tiles[y][x] == Tile.FLOOR}
    dirt = {c for c in floor if ground and ground[c[1]][c[0]] == Ground.DIRT}
    bare = {c for c in floor if ground and ground[c[1]][c[0]] != Ground.GRASS}
    objects = {(o.x, o.y) for o in game_map.objects}
    sizes = tileset.prop_sizes(spec.kit)
    taken = bare | objects | {c for b in game_map.buildings for c in _cells(b)}
    taken |= prop_cells(game_map.props, sizes)
    taken |= {(c.x, c.y) for c in game_map.crops}
    grove = {c for z in zones if _fill(spec, z.kind) == "grove" for c in _shaped(spec, z)}
    zoned = {c for z in zones for c in _shaped(spec, z)}
    doors = {(x, y) for y in range(h) for x in range(w) if tiles[y][x] == Tile.DOOR}
    beside = {n for c in objects | doors for n in neighbors(c)} | {
        _front(b) for b in game_map.buildings
    }
    clear = {n for c in zoned for n in neighbors(c)} - grove | beside
    edge = _distances(floor, {c for c in floor if any(n not in floor for n in neighbors(c))})
    to_path = _distances(floor, dirt)
    noise = _blend(rng, w, h, DECOR_PATCH)

    def pick(group: list[str]) -> str | None:
        return (
            rng.choices(group, [kit.decor_weights.get(k, 1) for k in group])[0] if group else None
        )

    blockers = [k for k in kit.decor if k in blocking]
    flat = [k for k in kit.decor if k not in blocking]
    decor: dict[Cell, str] = {}
    for cell in sorted(floor - taken - (zoned - grove), key=lambda c: (c[1], c[0])):
        near_edge = max(0.0, 1 - (edge.get(cell, w) - 1) / EDGE_REACH)
        if cell in grove:
            chance, block = GROVE_CHANCE, 0.9
        else:
            away = min(1.0, to_path[cell] / (PATH_CLEAR + 1)) if cell in to_path else 1.0
            chance = DECOR_CHANCE[spec.decor] * (0.2 + 2 * noise(cell)) * (1 + 2 * near_edge) * away
            block = 0.2 + 0.5 * near_edge
        if rng.random() >= chance:
            continue
        kind = pick(blockers) if rng.random() < block and cell not in clear else None
        if kind := kind or pick(flat):
            decor[cell] = kind

    base = {(o.x, o.y) for o in game_map.objects if o.kind in BLOCKING_KINDS}
    base |= building_walls(game_map.buildings)
    blocking_props = tileset.blocking_props(spec.kit)
    base |= prop_cells([p for p in game_map.props if p.kind in blocking_props], sizes)
    areas = _areas(tiles, base, doors or objects)
    while True:
        blocked = {c for c, k in decor.items() if k in blocking}
        cut_off = {
            c
            for start, area in areas
            for c in area - blocked - reachable(tiles, base | blocked, start)
        }
        if not cut_off:
            break
        for cell in {n for c in cut_off for n in neighbors(c)} & blocked:
            del decor[cell]
    return [
        Decor(kind=k, x=x, y=y) for (x, y), k in sorted(decor.items(), key=lambda d: d[0][::-1])
    ]


def _areas(
    tiles: list[list[Tile]], blocked: set[Cell], starts: set[Cell]
) -> list[tuple[Cell, set[Cell]]]:
    """Each separate area reachable from the starts, with one start in it. Checking an area from
    one start, not from all of them, catches decor splitting it in two."""
    areas: list[tuple[Cell, set[Cell]]] = []
    for start in sorted(starts):
        if not any(start in area for _, area in areas):
            areas.append((start, reachable(tiles, blocked, start)))
    return areas


def _distances(cells: set[Cell], sources: set[Cell]) -> dict[Cell, int]:
    """Steps from each of `cells` to the nearest source, over `cells`; a source is 1 step."""
    dist = dict.fromkeys(sources, 1)
    queue = deque(sorted(sources))
    while queue:
        cell = queue.popleft()
        for n in neighbors(cell):
            if n in cells and n not in dist:
                dist[n] = dist[cell] + 1
                queue.append(n)
    return dist


def _blend(rng: Random, w: int, h: int, patch: int) -> Callable[[Cell], float]:
    """A seeded value from 0 to 1 per cell, blended between seeded values `patch` cells apart."""
    grid_w, grid_h = w // patch + 2, h // patch + 2
    peaks = [[rng.random() for _ in range(grid_w)] for _ in range(grid_h)]

    def value(cell: Cell) -> float:
        gx, fx = divmod(cell[0] / patch, 1)
        gy, fy = divmod(cell[1] / patch, 1)
        gx, gy = int(gx), int(gy)
        top = peaks[gy][gx] * (1 - fx) + peaks[gy][gx + 1] * fx
        bottom = peaks[gy + 1][gx] * (1 - fx) + peaks[gy + 1][gx + 1] * fx
        return top * (1 - fy) + bottom * fy

    return value


def _rectangle(spec: MapSpec, rng: Random) -> tuple[list[list[Tile]], list[Cell]]:
    w, h = spec.width, spec.height
    tiles = [
        [Tile.WALL if x in (0, w - 1) or y in (0, h - 1) else Tile.FLOOR for x in range(w)]
        for y in range(h)
    ]
    return tiles, _place_doors(spec, rng)


def _furnish(
    spec: MapSpec, rng: Random, tiles: list[list[Tile]], doors: list[Cell], *, fits: bool = True
) -> Layout:
    """Put the doors, zones, and objects on an outline, and count the misses."""
    w, h = spec.width, spec.height
    for x, y in doors:
        tiles[y][x] = Tile.DOOR

    free = [(x, y) for y in range(h) for x in range(w) if tiles[y][x] == Tile.FLOOR]
    interior = set(free)
    entrances = [_inside(tiles, d) for d in doors]
    total = sum(o.count for o in spec.objects)
    zones, missing_zones = _place_zones(spec, rng, tiles, entrances, len(free) - total)
    zone_cells = {cell for zone in zones for cell in _cells(zone)}
    free = [cell for cell in free if cell not in zone_cells]  # Zones fill in their own content.
    rng.shuffle(free)
    homes: list[Building | None] = []
    animals: list[Animal] = []
    for zone in zones:
        fill = _fill(spec, zone.kind)
        home = (
            _house(zone, rng)
            if fill == "house"
            else _pen(zone, rng, spec.kit)
            if fill == "pen"
            else None
        )
        if home and home.kind == "pen":
            animals += _herd(home, rng, spec.kit)
        homes.append(home)
    houses = [house for house in homes if house]
    walls = building_walls(houses)
    interior -= walls
    paths, missing_paths = _lay_paths(tiles, entrances, zones, homes, rng) if zones else ([], 0)
    dirt = set(paths)
    blockers = sum(o.count for o in spec.objects if o.kind in BLOCKING_KINDS)
    if (
        len(free) - len(dirt.intersection(free)) < blockers
    ):  # No room left off the paths for blocking objects.
        paths, dirt, missing_paths = [], set(), len(entrances) + len(zones)

    counts = {o.kind: o.count for o in spec.objects}
    gaps = _min_distances(spec)
    walkers = sum(n for kind, n in counts.items() if kind not in BLOCKING_KINDS)
    room = len(interior) - blockers  # The most cells the network can take.

    # Insertion-ordered, so ties never depend on how a set hashes.
    entrance = _inside(tiles, doors[0]) if doors else (free[0] if free else None)
    network: dict[Cell, None] = {entrance: None} if entrance is not None else {}
    network.update(dict.fromkeys(paths))  # Blocking objects never go on the network.
    for door in doors[1:]:
        cell = _inside(tiles, door)
        path = _path(cell, network, interior, set(), rng) or _shortest_path(cell, network, interior)
        for step in (cell, *path):
            network[step] = None
    if network:
        for zone, home in zip(zones, homes, strict=True):  # So blocking objects can't cut one off.
            cell = _front(home) if home else (zone.x + zone.width // 2, zone.y + zone.height // 2)
            path = _path(cell, network, interior, set(), rng) or _shortest_path(
                cell, network, interior
            )
            for step in (cell, *path):
                network[step] = None

    blocked: set[Cell] = set()
    walkable: set[Cell] = set()  # Set once every blocking object is down.
    placed: list[tuple[ObjectKind, Cell]] = []
    unreachable = too_close = 0

    def steps_to_add(kind: ObjectKind, cell: Cell) -> list[Cell] | None:
        """The network cells this spot needs, or None if the object can't go there."""
        if kind not in (ObjectKind.PLAYER_SPAWN, ObjectKind.CHEST):
            if kind in BLOCKING_KINDS:
                return None if cell in network else []
            return [] if cell in walkable else None
        if cell in network:
            return [] if kind == ObjectKind.PLAYER_SPAWN else None
        if kind == ObjectKind.CHEST and not network.keys().isdisjoint(neighbors(cell)):
            return []
        if len(network) >= room:  # Skips the slow path search once nothing more can join.
            return None
        path = _path(cell, network, interior, blocked, rng)
        if path is None:
            return None
        steps = [cell, *path] if kind == ObjectKind.PLAYER_SPAWN else path
        return steps if len(network) + len(steps) <= room else None

    def place(kind: ObjectKind) -> None:
        nonlocal unreachable, too_close
        for _ in range(counts.get(kind, 0)):
            if not free:
                unreachable += 1
                continue
            best: tuple[int, Cell, list[Cell]] | None = None
            for tried, cell in enumerate(free):
                if best is not None and tried >= CANDIDATES:
                    break
                breaks = _distance_breaks(kind, cell, placed, gaps)
                if best is None or breaks < best[0]:
                    steps = steps_to_add(kind, cell)
                    if steps is not None:
                        best = (breaks, cell, steps)
                        if breaks == 0:
                            break
            if best is None:
                unreachable += 1
                off_path = [cell for cell in free if cell not in dirt] or free
                best = (_distance_breaks(kind, off_path[0], placed, gaps), off_path[0], [])
            breaks, cell, steps = best
            too_close += breaks
            network.update(dict.fromkeys(steps))
            free.remove(cell)
            placed.append((kind, cell))
            if kind in BLOCKING_KINDS:
                blocked.add(cell)

    place(ObjectKind.PLAYER_SPAWN)
    place(ObjectKind.CHEST)
    # So every walking object has a reachable cell, which can't be in a zone.
    _grow(network, walkers, interior, blocked, rng, zone_cells)
    for kind in ObjectKind:
        if kind in BLOCKING_KINDS and kind != ObjectKind.CHEST:
            place(kind)
    if entrance is not None:
        walkable.update(reachable(tiles, blocked | walls, entrance))
    for kind in ObjectKind:
        if kind not in BLOCKING_KINDS and kind != ObjectKind.PLAYER_SPAWN:
            place(kind)

    objects = [MapObject(kind=kind.value, x=x, y=y) for kind, (x, y) in placed]
    # Last, so a farm plot leaves the rest of the map as it would be without one.
    fields = [_till(zone, rng, spec.kit) for zone in zones if _fill(spec, zone.kind) == "tilled"]
    tilled = {cell for rows, _ in fields for cell in rows} - dirt
    crops = [crop for _, plot in fields for crop in plot if (crop.x, crop.y) in tilled]

    paved = {
        c
        for zone in zones
        if load_tileset().zone(spec.kit, zone.kind, spec.recipes).paved
        for c in _shaped(spec, zone)
        if tiles[c[1]][c[0]] == Tile.FLOOR
    }

    def ground_at(cell: Cell) -> Ground:
        if cell in tilled:
            return Ground.TILLED
        return Ground.PAVED if cell in paved else Ground.DIRT if cell in dirt else Ground.GRASS

    painted = dirt or tilled or paved
    ground = [[ground_at((x, y)) for x in range(w)] for y in range(h)] if painted else None
    props = _furnish_zones(spec, rng, tiles, zones, placed, walls, doors)
    game_map = GameMap(
        width=w,
        height=h,
        tiles=tiles,
        objects=objects,
        ground=ground,
        boundary=spec.boundary,
        buildings=houses,
        animals=animals,
        crops=crops,
        props=props,
    )
    return (
        game_map,
        zones,
        (
            spec.doors - len(doors),
            int(not fits),
            unreachable,
            missing_zones,
            missing_paths,
            too_close,
        ),
    )


def _furnish_zones(
    spec: MapSpec,
    rng: Random,
    tiles: list[list[Tile]],
    zones: list[Zone],
    placed: list[tuple[ObjectKind, Cell]],
    walls: set[Cell],
    doors: list[Cell],
) -> list[Prop]:
    """The props the arranged zones lay out, less those that cut off a cell the player could
    reach without them, leave a blocking object or a mark with no reachable cell beside it, or
    fill the map past its max_density. Marks go last."""
    tileset = load_tileset()
    entries = [tileset.zone(spec.kit, z.kind, spec.recipes) for z in zones]
    if not any(e.fill == "arrange" for e in entries):
        return []
    sizes = tileset.prop_sizes(spec.kit)
    arranged = [z for z, e in zip(zones, entries, strict=True) if e.fill == "arrange"]
    props = [
        (prop, prop.kind == entry.mark)
        for zone in arranged
        for entry in [tileset.zone(spec.kit, zone.kind, spec.recipes)]
        for prop in _arrange(zone, entry, sizes, rng)
    ]
    blocking = tileset.blocking_props(spec.kit)
    base = {cell for kind, cell in placed if kind in BLOCKING_KINDS} | walls
    areas = _areas(tiles, base, set(doors))
    open_floor = set().union(*(area for _, area in areas))
    # The blocking objects the player can stand beside, which no prop may wall in.
    beside = [
        near
        for kind, cell in placed
        if kind in BLOCKING_KINDS
        for near in [{cell, *neighbors(cell)}]
        if not open_floor.isdisjoint(near)
    ]
    cap = next((r.max for r in spec.rules if isinstance(r, MaxDensityRule)), None)
    room = interior(tiles)

    def filled() -> float:
        return density(len(placed) + len(prop_cells([p for p, _ in props], sizes)), room)

    # Dropping a prop for density can bare floor that other props wall in, so each drop is
    # checked for reachability again.
    while True:
        blocked = prop_cells([p for p, _ in props if p.kind in blocking], sizes)
        reach = [reachable(tiles, base | blocked, start) for start, _ in areas]
        cut_off = {
            c for (_, area), near in zip(areas, reach, strict=True) for c in area - blocked - near
        }
        walkable = set().union(*reach)
        marks = [prop_cells([p], sizes) for p, is_mark in props if is_mark]
        stuck = set().union(
            *(near for near in beside if walkable.isdisjoint(near)),
            *(near for cells in marks for near in [cells.union(*map(neighbors, cells))]
              if walkable.isdisjoint(near)),
        )  # fmt: skip
        if not cut_off and not stuck:
            if cap is None or filled() <= cap or all(m for _, m in props):
                break
            last = max(i for i, (_, m) in enumerate(props) if not m)
            props = props[:last] + props[last + 1 :]
            continue
        around = {n for c in cut_off for n in neighbors(c)} | stuck
        # A mark that doesn't block may be what's stuck, so it goes too.
        hit = [
            (p, m)
            for p, m in props
            if (m or p.kind in blocking) and not prop_cells([p], sizes).isdisjoint(around)
        ]
        drop = [(p, m) for p, m in hit if not m] or hit
        props = [pm for pm in props if pm not in drop]
    return [p for p, _ in props]


def _arrange(
    zone: Zone, entry: ZoneEntry, sizes: dict[str, tuple[int, int]], rng: Random
) -> list[Prop]:
    """An arranged zone's mark and pieces, each wholly inside the zone and on no other. Kinds
    the kit has no tile for are left out; without its mark, the zone lays out nothing."""
    inside = set(_shape(zone, entry.shape))
    taken: set[Cell] = set()
    props: list[Prop] = []

    def put(kind: str, x: int, y: int, gap: int = 0) -> bool:
        """Lays a prop out, if it fits on free cells, `gap` cells from any other."""
        w, h = sizes[kind]
        cells = {(x + dx, y + dy) for dy in range(h) for dx in range(w)}
        near = any(x - gap <= tx < x + w + gap and y - gap <= ty < y + h + gap for tx, ty in taken)
        if not cells <= inside or near:
            return False
        taken.update(cells)
        props.append(Prop(kind=kind, x=x, y=y))
        return True

    if entry.mark not in sizes:
        return []
    mark_w, mark_h = sizes[entry.mark]
    mark_x = zone.x + (zone.width - mark_w) // 2
    top = zone.height - mark_h if entry.mark_at == "bottom" else (zone.height - mark_h) // 2
    if not put(entry.mark, mark_x, zone.y + top):
        return []
    mark = (mark_x, zone.y + top, mark_w, mark_h)
    for piece in entry.pieces:
        kinds = [k for k in piece.kinds if k in sizes]
        if not kinds:
            continue
        size = (max(sizes[k][0] for k in kinds), max(sizes[k][1] for k in kinds))
        spots = _piece_spots(zone, piece, size, mark)
        if piece.place in ("column", "scatter"):
            rng.shuffle(spots)
        count = rng.randint(*piece.count) if piece.count else len(spots)
        for x, y in spots:
            if count == 0:
                break
            # Pieces in a run are spaced by their spots; scattered ones keep their gap here.
            gap = piece.gap if piece.place == "scatter" else 0
            count -= put(rng.choice(kinds), x, y, gap)
    return props


def _piece_spots(
    zone: Zone, piece: ZonePiece, size: tuple[int, int], mark: tuple[int, int, int, int]
) -> list[Cell]:
    """The top-left cells a zone's piece may go on, in order."""
    w, h = size
    step_x, step_y = w + piece.gap, h + piece.gap
    left, top, right, bottom = zone.x, zone.y, zone.x + zone.width, zone.y + zone.height
    mark_x, mark_y, mark_w, _ = mark
    column = mark_x + (mark_w - w) // 2

    def run(start: int, length: int, size: int, step: int) -> range:
        """As many pieces as fit in `length`, `step` apart and centered."""
        fit = (length + piece.gap) // step
        return range(
            start + (length - fit * step + piece.gap) // 2, start + length - size + 1, step
        )

    match piece.place:
        case "top_row":
            return [(x, top) for x in run(left, zone.width, w, step_x)]
        case "column":
            return [(column, y) for y in range(top, bottom - h + 1, step_y)]
        case "column_top":
            return [(column, top)]
        case "column_bottom":
            return [(column, bottom - h)]
        case "rows":
            return [
                (x, y)
                for y in run(top, zone.height, h, step_y)
                for x in run(left, zone.width, w, step_x)
            ]
        case "corners":
            return [(left, top), (right - w, top), (left, bottom - h), (right - w, bottom - h)]
        case "beside_mark":
            return [(mark_x - w - piece.gap, mark_y), (mark_x + mark_w + piece.gap, mark_y)]
        case "scatter":
            return [(x, y) for y in range(top, bottom - h + 1) for x in range(left, right - w + 1)]


def _fill(spec: MapSpec, kind: str) -> str:
    """How a zone of this kind fills in, in the spec's kit."""
    return load_tileset().zone(spec.kit, kind, spec.recipes).fill


def _shaped(spec: MapSpec, zone: Zone) -> list[Cell]:
    """The cells of its box a zone covers, by its kit's shape for it."""
    return _shape(zone, load_tileset().zone(spec.kit, zone.kind, spec.recipes).shape)


def _shape(zone: Zone, shape: ZoneShape) -> list[Cell]:
    """The cells of its box a zone of this shape covers."""
    cells = _cells(zone)
    if shape == "box" or min(zone.width, zone.height) < 3:
        return cells
    right, bottom = zone.x + zone.width - 1, zone.y + zone.height - 1
    return [(x, y) for x, y in cells if x not in (zone.x, right) or y not in (zone.y, bottom)]


def _cells(zone: Zone | Building) -> list[Cell]:
    return [
        (x, y)
        for y in range(zone.y, zone.y + zone.height)
        for x in range(zone.x, zone.x + zone.width)
    ]


def _place_zones(
    spec: MapSpec, rng: Random, tiles: list[list[Tile]], entrances: list[Cell], budget: int
) -> tuple[list[Zone], int]:
    """Zones at seeded spots, largest first, and how many found no spot. A zone and the ring of
    cells around it are all floor, so it stays off the boundary, and that ring keeps zones
    apart and off the cells inside the doors. Farm plots keep more than FARM_GAP cells apart, so
    each still reads as its own plot. Zones cover at most `budget` cells, so every object still
    has a cell."""
    taken = set(entrances)
    farms: set[Cell] = set()
    zones: list[Zone] = []
    missing = 0
    wanted = [(z.kind, *z.size(spec.kit, spec.recipes)) for z in spec.zones for _ in range(z.count)]
    for kind, zone_w, zone_h in sorted(wanted, key=lambda z: -z[1] * z[2]):
        spots = [
            (x, y)
            for y in range(1, spec.height - zone_h)
            for x in range(1, spec.width - zone_w)
            if all(
                tiles[cy][cx] == Tile.FLOOR and (cx, cy) not in taken
                for cy in range(y - 1, y + zone_h + 1)
                for cx in range(x - 1, x + zone_w + 1)
            )
            and (
                _fill(spec, kind) != "tilled"
                or all(
                    (cx, cy) not in farms
                    for cy in range(y - FARM_GAP, y + zone_h + FARM_GAP)
                    for cx in range(x - FARM_GAP, x + zone_w + FARM_GAP)
                )
            )
        ]
        if not spots or zone_w * zone_h > budget:
            missing += 1
            continue
        budget -= zone_w * zone_h
        x, y = rng.choice(spots)
        zone = Zone(kind=kind, x=x, y=y, width=zone_w, height=zone_h)
        zones.append(zone)
        taken.update(_cells(zone))
        if _fill(spec, kind) == "tilled":
            farms.update(_cells(zone))
    return zones, missing


def _place_doors(spec: MapSpec, rng: Random) -> list[Cell]:
    w, h = spec.width, spec.height
    walls = (("top", w), ("bottom", w), ("left", h), ("right", h))
    pool = [wall for wall, length in walls for _ in range(doors_on_wall(length))]
    chosen = rng.sample(pool, spec.doors)
    return [
        *((x, 0) for x in _door_positions(w, chosen.count("top"), rng)),
        *((x, h - 1) for x in _door_positions(w, chosen.count("bottom"), rng)),
        *((0, y) for y in _door_positions(h, chosen.count("left"), rng)),
        *((w - 1, y) for y in _door_positions(h, chosen.count("right"), rng)),
    ]


def _door_positions(length: int, count: int, rng: Random) -> list[int]:
    """Door centers along a wall, spaced as `doors_on_wall` needs. `slack` is the spare cells."""
    slack = length - 2 - 3 * count
    shifts = sorted(rng.randint(0, slack) for _ in range(count))
    return [2 + 3 * i + shift for i, shift in enumerate(shifts)]


def _house(zone: Zone, rng: Random) -> Building | None:
    """A house at the top of its zone, at a seeded width and place, with the zone's last row
    left in front of it. Its door is on its bottom row, away from the corners. None if the
    zone is too small for a whole house and its front row."""
    height = HOUSE_SMALLEST[1]
    if zone.width < HOUSE_SMALLEST[0] or zone.height <= height:
        return None
    width = rng.randint(HOUSE_SMALLEST[0], min(HOUSE_LARGEST[0], zone.width))
    x = zone.x + rng.randint(0, zone.width - width)
    door = rng.randint(1, width - 2)
    return Building(x=x, y=zone.y, width=width, height=height, door=door)


def _till(zone: Zone, rng: Random, kit: str) -> tuple[list[Cell], list[Crop]]:
    """Parallel rows of tilled soil across a farm plot, a row of grass between each two, with
    crops on most cells: one of the kit's plants a row, or of any kit's if it has none, at mixed
    growth stages. The rows run down or across, picked by the seed, unless the plot is one cell
    thick, when they run along it."""
    plants = list(load_tileset().kits[kit].crops) or get_args(CropPlant)
    if zone.width < 2 or zone.height < 2:
        across = zone.width >= zone.height
    else:
        across = rng.random() < 0.5
    length, breadth = (zone.width, zone.height) if across else (zone.height, zone.width)
    first = rng.randint(0, 1) if breadth % 2 == 0 else 0  # An odd plot has rows on both edges.
    tilled: list[Cell] = []
    crops: list[Crop] = []
    for row in range(first, breadth, 2):
        plant = rng.choice(plants)
        for along in range(length):
            x, y = (zone.x + along, zone.y + row) if across else (zone.x + row, zone.y + along)
            tilled.append((x, y))
            if rng.random() < CROP_CHANCE:
                crops.append(Crop(plant=plant, stage=rng.randint(1, CROP_STAGES), x=x, y=y))
    return tilled, crops


def _pen(zone: Zone, rng: Random, kit: str) -> Building | None:
    """A fence around the zone but its last row, which is left in front of the gate. The gate is
    on the fence's bottom row, at a seeded place with a post on each side. None if the zone is
    too small for a yard and its front row."""
    if zone.width < PEN_SMALLEST[0] or zone.height <= PEN_SMALLEST[1]:
        return None
    width, height = zone.width, zone.height - 1
    door = rng.randint(2, width - 3) if width >= 5 else 1
    return Building(kind="pen", x=zone.x, y=zone.y, width=width, height=height, door=door)


def _herd(pen: Building, rng: Random, kit: str) -> list[Animal]:
    """A seeded kind of the kit's animals, or of any kit's if it has none, about the pen's yard."""
    yard = [
        (pen.x + dx, pen.y + dy)
        for dy in range(1, pen.height - 1)
        for dx in range(1, pen.width - 1)
    ]
    kind = rng.choice(list(load_tileset().kits[kit].animals) or get_args(AnimalKind))
    herd = rng.sample(yard, rng.randint(1, min(PEN_ANIMALS, len(yard))))
    return [Animal(kind=kind, x=x, y=y) for x, y in sorted(herd)]


def _front(house: Building) -> Cell:
    """The cell in front of a house's door."""
    x, y = house.door_cell()
    return x, y + 1


def _lay_paths(
    tiles: list[list[Tile]],
    entrances: list[Cell],
    zones: list[Zone],
    homes: list[Building | None],
    rng: Random,
) -> tuple[list[Cell], int]:
    """Dirt paths, two cells wide, joining every entrance and zone into one network. A path is a
    run of 2x2 squares, each a step from the last, so it is never thinner than two cells. It
    takes the cheapest route, diagonals included, over costs blended between seeded values
    PATH_PATCH cells apart, so it bends around costly ground in gentle curves instead of an L.
    It runs on floor outside the zones, and reaches a zone at the floor ring around it, or a
    house's zone, `homes[i]` for zone i, at its door. Returns the path cells and how many
    targets it couldn't reach."""
    houses = [home for home in homes if home]
    zone_cells = {
        cell for zone, home in zip(zones, homes, strict=True) if not home for cell in _cells(zone)
    } | {cell for house in houses for cell in _cells(house)}
    open_cells = {
        (x, y)
        for y, row in enumerate(tiles)
        for x, tile in enumerate(row)
        if tile == Tile.FLOOR and (x, y) not in zone_cells
    }
    squares = sorted(c for c in open_cells if all(s in open_cells for s in _square(c)))
    noise = _blend(rng, len(tiles[0]), len(tiles), PATH_PATCH)
    costs = {cell: 1 + 4 * noise(cell) for cell in squares}

    targets = [{c for c in squares if entrance in _square(c)} for entrance in entrances]
    for zone, home in zip(zones, homes, strict=True):
        if home:
            targets.append({c for c in squares if _front(home) in _square(c)})
            continue
        ring = {n for cell in _cells(zone) for n in neighbors(cell)} - zone_cells
        targets.append({c for c in squares if not ring.isdisjoint(_square(c))})
    missing = sum(not t for t in targets)
    targets = [t for t in targets if t]
    if not targets:
        return [], missing
    route: dict[Cell, None] = {rng.choice(sorted(targets[0])): None}
    for target in targets[1:]:
        if target.isdisjoint(route):
            steps = _cheapest(route, target, costs)
            missing += not steps
            route.update(dict.fromkeys(steps))
    return list(dict.fromkeys(cell for square in route for cell in _square(square))), missing


STEPS_8 = [(0, -1), (1, 0), (0, 1), (-1, 0), (1, -1), (1, 1), (-1, 1), (-1, -1)]


def _square(cell: Cell) -> tuple[Cell, Cell, Cell, Cell]:
    x, y = cell
    return (x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)


def _cheapest(starts: dict[Cell, None], goals: set[Cell], cost: dict[Cell, float]) -> list[Cell]:
    """The cheapest steps from any start to a goal, over cells with a cost, or [] if none."""
    queue = [(0.0, i, cell) for i, cell in enumerate(starts)]
    came: dict[Cell, Cell | None] = dict.fromkeys(starts)
    best = {cell: 0.0 for cell in starts}
    order = len(queue)
    while queue:
        dist, _, cell = heapq.heappop(queue)
        if dist > best[cell]:
            continue
        if cell in goals:
            steps = []
            while (prev := came[cell]) is not None:
                steps.append(cell)
                cell = prev
            return steps[::-1]
        x, y = cell
        for dx, dy in STEPS_8:
            nxt = (x + dx, y + dy)
            if nxt not in cost:
                continue
            step = cost[nxt] * (DIAGONAL if dx and dy else 1)
            if dist + step < best.get(nxt, float("inf")):
                best[nxt] = dist + step
                came[nxt] = cell
                order += 1
                heapq.heappush(queue, (best[nxt], order, nxt))
    return []


def _inside(tiles: list[list[Tile]], door: Cell) -> Cell:
    """The cell a door opens into: across from its first side outside."""
    x, y = door
    top, bottom, left, _ = outside_sides(tiles, door)
    if top or bottom:
        return x, y + (1 if top else -1)
    return x + (1 if left else -1), y


def _organic_outline(
    spec: MapSpec, rng: Random
) -> tuple[list[list[Tile]], list[Cell], bool] | None:
    """One seeded organic outline, its doors (up to spec.doors), and whether it fits the spec:
    a spot for each door, room for the objects and door entrances, and under any density cap.
    None if the blob filled its whole box."""
    tiles = organic(spec.width, spec.height, rng)
    if not any(Tile.VOID in row for row in tiles):
        return None
    doors = _outline_doors(tiles, spec.doors, rng)
    total = sum(o.count for o in spec.objects)
    floor = sum(row.count(Tile.FLOOR) for row in tiles)
    cap = next((r.max for r in spec.rules if isinstance(r, MaxDensityRule)), None)
    # Room for every object, and for the cell inside each door, which stays walkable.
    fits = len(doors) == spec.doors and floor >= total + spec.doors
    if cap is not None:
        fits = fits and density(total, interior(tiles)) <= cap
    return tiles, doors, fits


def _outline_doors(tiles: list[list[Tile]], count: int, rng: Random) -> list[Cell]:
    """Door spots on straight runs of wall, spread out: the first at random, each next one as
    far as it can be from those chosen. A spot needs straight wall on both sides along the run,
    for the door's ends, so an end never covers a corner, and floor across from the outside.
    The wall past each end isn't an inner corner either, whose bend a two-row wall draws into
    the cell above it, so a side door's end there would cover it.
    Spots stay 3 apart, so doors never share a wall end. Returns as many as fit, up to `count`."""
    spots = []
    for y, row in enumerate(tiles):
        for x, tile in enumerate(row):
            sides = outside_sides(tiles, (x, y))
            if tile != Tile.WALL or sum(sides) != 1:
                continue
            across = sides[0] or sides[1]
            along = ((x - 1, y), (x + 1, y)) if across else ((x, y - 1), (x, y + 1))
            past = ((x - 2, y), (x + 2, y)) if across else ((x, y - 2), (x, y + 2))
            ix, iy = _inside(tiles, (x, y))
            if (
                tiles[iy][ix] == Tile.FLOOR
                and all(
                    tiles[b][a] == Tile.WALL and outside_sides(tiles, (a, b)) == sides
                    for a, b in along
                )
                and all(any(outside_sides(tiles, cell)) for cell in past)
            ):
                spots.append((x, y))
    if not spots or count == 0:
        return []
    chosen = [rng.choice(spots)]
    while len(chosen) < count:

        def gap(spot: Cell) -> int:
            return min(abs(spot[0] - x) + abs(spot[1] - y) for x, y in chosen)

        far = max(spots, key=gap)
        if gap(far) < 3:
            break
        chosen.append(far)
    return chosen


def _path(
    cell: Cell, network: dict[Cell, None], interior: set[Cell], blocked: set[Cell], rng: Random
) -> list[Cell] | None:
    """The cells between `cell` and the nearest network cell, stepping straight toward it, or
    None if blocked on the way. A step must stay on the floor: in a rectangle it always does,
    but an organic outline can bend in between."""
    x, y = cell
    target_x, target_y = min(network, key=lambda c: abs(c[0] - x) + abs(c[1] - y))
    path = []
    while (x, y) != (target_x, target_y):
        steps = []
        if x != target_x:
            steps.append((x + (1 if target_x > x else -1), y))
        if y != target_y:
            steps.append((x, y + (1 if target_y > y else -1)))
        steps = [step for step in steps if step not in blocked and step in interior]
        if not steps:
            return None
        x, y = rng.choice(steps)
        path.append((x, y))
    return path[:-1]  # The last step is already in the network.


def _shortest_path(cell: Cell, network: dict[Cell, None], interior: set[Cell]) -> list[Cell]:
    """The cells between `cell` and the network along a shortest walk on the floor, for when the
    straight path is cut by the outline. Empty if `cell` is in the network or can't reach it."""
    came: dict[Cell, Cell | None] = {cell: None}
    queue = deque([cell])
    while queue:
        current = queue.popleft()
        if current in network:
            path = []
            step = came[current]
            while step is not None and step != cell:
                path.append(step)
                step = came[step]
            return path
        for step in neighbors(current):
            if step in interior and step not in came:
                came[step] = current
                queue.append(step)
    return []


def _grow(
    network: dict[Cell, None],
    size: int,
    interior: set[Cell],
    blocked: set[Cell],
    rng: Random,
    uncounted: set[Cell] | frozenset[Cell] = frozenset(),
) -> None:
    """Add cells next to the network, at random, until it has `size` cells outside
    `uncounted`."""
    frontier = list(network)
    counted = sum(cell not in uncounted for cell in network)
    while counted < size and frontier:
        for cell in neighbors(frontier.pop(rng.randrange(len(frontier)))):
            if counted < size and cell in interior and cell not in blocked and cell not in network:
                network[cell] = None
                frontier.append(cell)
                counted += cell not in uncounted


def _min_distances(spec: MapSpec) -> dict[ObjectKind, dict[ObjectKind, int]]:
    """For each kind, how far it must stay from each other kind."""
    gaps: dict[ObjectKind, dict[ObjectKind, int]] = {}
    for rule in spec.rules:
        if isinstance(rule, MinDistanceRule):
            gaps.setdefault(rule.a, {})[rule.b] = rule.tiles
            gaps.setdefault(rule.b, {})[rule.a] = rule.tiles
    return gaps


def _distance_breaks(
    kind: ObjectKind,
    cell: Cell,
    placed: list[tuple[ObjectKind, Cell]],
    gaps: dict[ObjectKind, dict[ObjectKind, int]],
) -> int:
    limits = gaps.get(kind)
    if not limits:
        return 0
    x, y = cell
    return sum(
        1
        for other, (ox, oy) in placed
        if other in limits and abs(x - ox) + abs(y - oy) < limits[other]
    )
