// Map edits. Each returns a new map, or the same map when nothing changes.
import type {
  Building,
  GameMap,
  Ground,
  ObjectKind,
  Tile,
  Zone,
} from '../../api/client'

export const cellKey = (x: number, y: number) => `${x},${y}`

// Object index by cellKey. The editor keeps at most one object per cell; if a map has more,
// the first one in the list wins everywhere.
export function indexObjects(map: GameMap): Map<string, number> {
  const index = new Map<string, number>()
  map.objects.forEach((o, i) => {
    if (!index.has(cellKey(o.x, o.y))) index.set(cellKey(o.x, o.y), i)
  })
  return index
}

// Index of the object on a cell, or -1.
export function objectAt(map: GameMap, x: number, y: number): number {
  return indexObjects(map).get(cellKey(x, y)) ?? -1
}

// Building index by cellKey, for every cell a building covers. The first building wins.
export function indexBuildings(map: GameMap): Map<string, number> {
  const index = new Map<string, number>()
  ;(map.buildings ?? []).forEach((b, i) => {
    for (let y = b.y; y < b.y + b.height; y++)
      for (let x = b.x; x < b.x + b.width; x++)
        if (!index.has(cellKey(x, y))) index.set(cellKey(x, y), i)
  })
  return index
}

// Index of the building covering a cell, or -1.
export function buildingAt(map: GameMap, x: number, y: number): number {
  return indexBuildings(map).get(cellKey(x, y)) ?? -1
}

export const isDoor = (b: Building, x: number, y: number) =>
  x === b.x + b.door && y === b.y + b.height - 1

// Inside a pen's fence, where its animals stand and the player can walk.
export const inYard = (b: Building, x: number, y: number) =>
  b.kind === 'pen' &&
  x > b.x &&
  x < b.x + b.width - 1 &&
  y > b.y &&
  y < b.y + b.height - 1

export function paintTile(
  map: GameMap,
  x: number,
  y: number,
  tile: Tile,
): GameMap {
  if (map.tiles[y][x] === tile) return map
  const tiles = map.tiles.map((row) => [...row])
  tiles[y][x] = tile
  return { ...map, tiles }
}

// Places an object, replacing any object already on the cell.
export function placeObject(
  map: GameMap,
  x: number,
  y: number,
  kind: ObjectKind,
): GameMap {
  const i = objectAt(map, x, y)
  if (i === -1) return { ...map, objects: [...map.objects, { kind, x, y }] }
  if (map.objects[i].kind === kind) return map
  return { ...map, objects: map.objects.with(i, { kind, x, y }) }
}

// Erases the object on a cell, or else the building covering it, or else its decor, or else
// its crop. A house, pen, plaza landmark, or bare farm row takes its zone along, as the zone's
// main object. Maps saved before decor or crops existed have none.
export function eraseObject(map: GameMap, x: number, y: number): GameMap {
  const i = objectAt(map, x, y)
  if (i !== -1) return { ...map, objects: map.objects.toSpliced(i, 1) }
  const crops = map.crops ?? []
  const c = crops.findIndex((c) => c.x === x && c.y === y)
  if (c === -1 && zoneOf(map, x, y) !== -1) return eraseZone(map, x, y)
  const b = buildingAt(map, x, y)
  if (b !== -1) return { ...map, buildings: map.buildings.toSpliced(b, 1) }
  const decor = map.decor ?? []
  const d = decor.findIndex((d) => d.x === x && d.y === y)
  if (d !== -1) return { ...map, decor: decor.toSpliced(d, 1) }
  if (c !== -1) return { ...map, crops: crops.toSpliced(c, 1) }
  return map
}

export const inZone = (z: Zone, x: number, y: number) =>
  z.x <= x && x < z.x + z.width && z.y <= y && y < z.y + z.height

// A building wholly inside a zone belongs to it.
const holds = (z: Zone, b: Building) =>
  inZone(z, b.x, b.y) && inZone(z, b.x + b.width - 1, b.y + b.height - 1)

// Index of the zone covering a cell, or -1. The first zone wins.
export function zoneAt(map: GameMap, x: number, y: number): number {
  return (map.zones ?? []).findIndex((z) => inZone(z, x, y))
}

// The decor a plaza is built around.
const LANDMARKS: ReadonlySet<string> = new Set(['signpost', 'notice_board'])

const covers = (b: Building, x: number, y: number) =>
  b.x <= x && x < b.x + b.width && b.y <= y && y < b.y + b.height

// Index of the zone whose main object is on a cell, or -1. That is a house or pen zone's
// building, a farm plot's tilled rows and crops, or a plaza's landmark. A grove has none, nor
// does a plaza without a landmark.
export function zoneOf(map: GameMap, x: number, y: number): number {
  const i = zoneAt(map, x, y)
  if (i === -1) return -1
  const z = map.zones[i]
  const on = (t: { x: number; y: number }) => t.x === x && t.y === y
  const main =
    z.kind === 'house' || z.kind === 'pen'
      ? (map.buildings ?? []).some((b) => covers(b, x, y) && holds(z, b))
      : z.kind === 'farm_plot'
        ? map.ground?.[y]?.[x] === 2 || (map.crops ?? []).some(on)
        : z.kind === 'plaza' &&
          (map.decor ?? []).some((d) => on(d) && LANDMARKS.has(d.kind))
  return main ? i : -1
}

// Erases the zone covering a cell, with what is in it: its buildings, crops, and decor. Its
// farm rows turn back to grass; its paths stay. Maps saved before buildings or crops existed
// have none.
export function eraseZone(map: GameMap, x: number, y: number): GameMap {
  const i = zoneAt(map, x, y)
  if (i === -1) return map
  const z = map.zones[i]
  return {
    ...map,
    zones: map.zones.toSpliced(i, 1),
    buildings: (map.buildings ?? []).filter((b) => !holds(z, b)),
    crops: (map.crops ?? []).filter((c) => !inZone(z, c.x, c.y)),
    decor: (map.decor ?? []).filter((d) => !inZone(z, d.x, d.y)),
    ground: map.ground?.map((row, cy) =>
      row.map((g, cx) => (g === 2 && inZone(z, cx, cy) ? 0 : g)),
    ),
  }
}

// Moves the zone covering `from` so that cell lands on (x, y), with its buildings, crops,
// decor, and ground. The cells it leaves turn to grass, and decor it lands on is cleared. Does
// nothing if it would leave the map, or cover anything but floor, an object, another zone, or
// a building not its own.
export function moveZone(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
): GameMap {
  const i = zoneAt(map, from.x, from.y)
  if (i === -1) return map
  const z = map.zones[i]
  const dx = x - from.x
  const dy = y - from.y
  const moved = { ...z, x: z.x + dx, y: z.y + dy }
  if (!dx && !dy) return map
  if (moved.x < 0 || moved.y < 0) return map
  if (moved.x + moved.width > map.width || moved.y + moved.height > map.height)
    return map
  const objects = indexObjects(map)
  const buildings = indexBuildings(map)
  for (let cy = moved.y; cy < moved.y + moved.height; cy++)
    for (let cx = moved.x; cx < moved.x + moved.width; cx++) {
      const b = buildings.get(cellKey(cx, cy))
      if (
        map.tiles[cy][cx] !== 0 ||
        objects.has(cellKey(cx, cy)) ||
        map.zones.some((other, j) => j !== i && inZone(other, cx, cy)) ||
        (b !== undefined && !holds(z, map.buildings![b]))
      )
        return map
    }
  const shift = <T extends { x: number; y: number }>(t: T): T =>
    inZone(z, t.x, t.y) ? { ...t, x: t.x + dx, y: t.y + dy } : t
  const ground = map.ground?.map((row, cy) =>
    row.map((g, cx) =>
      inZone(moved, cx, cy)
        ? map.ground![cy - dy][cx - dx]
        : inZone(z, cx, cy)
          ? 0
          : g,
    ),
  )
  return {
    ...map,
    zones: map.zones.with(i, moved),
    buildings: (map.buildings ?? []).map((b) =>
      holds(z, b) ? { ...b, x: b.x + dx, y: b.y + dy } : b,
    ),
    crops: (map.crops ?? []).map(shift),
    decor: (map.decor ?? [])
      .filter((d) => inZone(z, d.x, d.y) || !inZone(moved, d.x, d.y))
      .map(shift),
    ground,
  }
}

// Paints a cell's ground. A wall or void cell turns to floor, so a brush clears forest; a door
// stays a door. A map without ground is grass everywhere.
export function paintGround(
  map: GameMap,
  x: number,
  y: number,
  ground: Ground,
): GameMap {
  const open = map.tiles[y][x] === 0 || map.tiles[y][x] === 2
  if ((map.ground?.[y][x] ?? 0) === ground && open) return map
  const rows = map.ground ?? map.tiles.map((row) => row.map((): Ground => 0))
  const next = open ? map : paintTile(map, x, y, 0)
  return { ...next, ground: rows.with(y, rows[y].with(x, ground)) }
}

// Moves the object on one cell to an empty cell. Does nothing if the target is taken.
export function moveObject(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
): GameMap {
  const i = objectAt(map, from.x, from.y)
  if (i === -1 || objectAt(map, x, y) !== -1) return map
  return { ...map, objects: map.objects.with(i, { ...map.objects[i], x, y }) }
}

// Moves the building covering `from` so that cell lands on (x, y), keeping its shape. Does
// nothing if it would leave the map or cover anything but floor, an object, or another
// building.
export function moveBuilding(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
): GameMap {
  const i = buildingAt(map, from.x, from.y)
  if (i === -1) return map
  const b = map.buildings[i]
  const moved = { ...b, x: b.x + x - from.x, y: b.y + y - from.y }
  if (moved.x === b.x && moved.y === b.y) return map
  const objects = indexObjects(map)
  const others = indexBuildings({
    ...map,
    buildings: map.buildings.toSpliced(i, 1),
  })
  for (let cy = moved.y; cy < moved.y + moved.height; cy++)
    for (let cx = moved.x; cx < moved.x + moved.width; cx++) {
      const key = cellKey(cx, cy)
      if (map.tiles[cy]?.[cx] !== 0 || objects.has(key) || others.has(key))
        return map
    }
  return { ...map, buildings: map.buildings.with(i, moved) }
}

// The cells on a straight line from one cell to another, both ends included, so a fast drag
// that skips cells still paints them.
export function line(
  from: { x: number; y: number },
  to: { x: number; y: number },
): { x: number; y: number }[] {
  const steps = Math.max(Math.abs(to.x - from.x), Math.abs(to.y - from.y))
  return Array.from({ length: steps + 1 }, (_, i) => ({
    x: Math.round(from.x + ((to.x - from.x) * i) / (steps || 1)),
    y: Math.round(from.y + ((to.y - from.y) * i) / (steps || 1)),
  }))
}
