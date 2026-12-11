// Map edits. Each returns a new map, or the same map when nothing changes.
import type {
  Building,
  Decor,
  GameMap,
  Ground,
  ObjectKind,
  Placeable,
  Prop,
  PropSizes,
  Tile,
} from '../../api/client'

type AnimalKind = NonNullable<GameMap['animals']>[number]['kind']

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

// The cells a prop covers: its kit's footprint from its top-left cell, or one cell for a kind
// `sizes` doesn't list.
export function propCells(p: Prop, sizes: PropSizes): Cell[] {
  const [width, height] = sizes[p.kind] ?? [1, 1]
  return Array.from({ length: width * height }, (_, i) => ({
    x: p.x + (i % width),
    y: p.y + Math.floor(i / width),
  }))
}

// Prop index by cellKey, for every cell a prop covers. The first prop wins.
export function indexProps(
  map: GameMap,
  sizes: PropSizes,
): Map<string, number> {
  const index = new Map<string, number>()
  ;(map.props ?? []).forEach((p, i) => {
    for (const { x, y } of propCells(p, sizes))
      if (!index.has(cellKey(x, y))) index.set(cellKey(x, y), i)
  })
  return index
}

// Index of the prop covering a cell, or -1.
export function propAt(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes,
): number {
  return indexProps(map, sizes).get(cellKey(x, y)) ?? -1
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

export type Side = 'top' | 'bottom' | 'left' | 'right'

// The wall a door here is in, as the kit draws it: the first side, top, bottom, left, then
// right, with the outside, off the map or void, beside it, and whose way out, straight across
// the void, doesn't run into the map again. Null where a door leads nowhere.
export function doorSide(map: GameMap, x: number, y: number): Side | null {
  const sides: [Side, number, number][] = [
    ['top', 0, -1],
    ['bottom', 0, 1],
    ['left', -1, 0],
    ['right', 1, 0],
  ]
  const tile = (cx: number, cy: number) => map.tiles[cy]?.[cx]
  const out = sides.find(([, dx, dy]) => {
    let [cx, cy] = [x + dx, y + dy]
    while (tile(cx, cy) === 3) [cx, cy] = [cx + dx, cy + dy]
    return tile(cx, cy) === undefined
  })
  return out?.[0] ?? null
}

// Whether a door here leads out. A door anywhere else leads nowhere, and the kit draws it as
// floor.
export const atEdge = (map: GameMap, x: number, y: number) =>
  doorSide(map, x, y) !== null

// Whether a door can go on a cell: a wall cell where it leads out, with floor right inside,
// on a straight run of wall so its ends never cover a corner, and not two cells from another
// door along the run, whose end would cover the same wall.
export function doorFits(
  map: GameMap,
  x: number,
  y: number,
  twoRow = true,
): boolean {
  if (map.tiles[y]?.[x] !== 1) return false
  const side = doorSide(map, x, y)
  if (!side || !opens(map, { x, y }) || !straight(map, { x, y }, twoRow))
    return false
  const [ax, ay] = side === 'top' || side === 'bottom' ? [2, 0] : [0, 2]
  return [-1, 1].every((s) => map.tiles[y + s * ay]?.[x + s * ax] !== 2)
}

export type BlockingKinds = {
  objects: ReadonlySet<string>
  props: ReadonlySet<string>
  decor: ReadonlySet<string>
}

const DEFAULT_BLOCKING: BlockingKinds = {
  objects: new Set(['chest']),
  props: new Set(),
  decor: new Set(),
}

// Cells walls and doors aside that a player can't step on, matching backend validator._blocked.
function blockedCells(
  map: GameMap,
  sizes: PropSizes,
  blocking: BlockingKinds,
): Set<string> {
  const blocked = new Set<string>()
  const taken = new Set<string>()
  for (const o of map.objects) {
    const key = cellKey(o.x, o.y)
    taken.add(key)
    if (blocking.objects.has(o.kind)) blocked.add(key)
  }
  for (const a of map.animals ?? []) taken.add(cellKey(a.x, a.y))
  for (const b of map.buildings ?? []) {
    for (const { x, y } of cellsOf(b)) {
      if (inYard(b, x, y)) continue
      const key = cellKey(x, y)
      taken.add(key)
      if (!isDoor(b, x, y)) blocked.add(key)
    }
  }
  for (const p of map.props ?? []) {
    const blocks = blocking.props.has(p.kind)
    for (const { x, y } of propCells(p, sizes)) {
      const key = cellKey(x, y)
      taken.add(key)
      if (blocks) blocked.add(key)
    }
  }
  for (const d of map.decor ?? []) {
    if (!blocking.decor.has(d.kind)) continue
    const key = cellKey(d.x, d.y)
    if (map.tiles[d.y]?.[d.x] === 0 && !taken.has(key)) blocked.add(key)
  }
  return blocked
}

// Whether placing a door at (x, y) would be reachable in the player's walkable area, matching
// backend validator._unreachable / _player_area.
export function doorReachable(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
  blocking: BlockingKinds = DEFAULT_BLOCKING,
): boolean {
  const blocked = blockedCells(map, sizes, blocking)
  const targetKey = cellKey(x, y)
  if (blocked.has(targetKey)) return false
  const walkableTile = (cx: number, cy: number) => {
    if (cx === x && cy === y) return true
    const t = map.tiles[cy]?.[cx]
    return t === 0 || t === 2
  }
  const doors: Cell[] = []
  const doorKeys = new Set<string>()
  for (let cy = 0; cy < map.tiles.length; cy++) {
    for (let cx = 0; cx < map.tiles[cy].length; cx++) {
      if (
        (cx === x && cy === y) ||
        (map.tiles[cy][cx] === 2 && doorSide(map, cx, cy) !== null)
      ) {
        doors.push({ x: cx, y: cy })
        doorKeys.add(cellKey(cx, cy))
      }
    }
  }
  const bfs = (start: Cell): Set<string> => {
    const startKey = cellKey(start.x, start.y)
    if (blocked.has(startKey) || !walkableTile(start.x, start.y))
      return new Set()
    const seen = new Set<string>([startKey])
    const queue: Cell[] = [start]
    for (let i = 0; i < queue.length; i++) {
      const { x: cx, y: cy } = queue[i]
      for (const [dx, dy] of [
        [1, 0],
        [-1, 0],
        [0, 1],
        [0, -1],
      ]) {
        const nx = cx + dx
        const ny = cy + dy
        if (
          ny < 0 ||
          ny >= map.tiles.length ||
          nx < 0 ||
          nx >= map.tiles[ny].length
        )
          continue
        const key = cellKey(nx, ny)
        if (!seen.has(key) && !blocked.has(key) && walkableTile(nx, ny)) {
          seen.add(key)
          queue.push({ x: nx, y: ny })
        }
      }
    }
    return seen
  }
  const mainArea = (starts: Cell[]): Set<string> => {
    let best = new Set<string>()
    let bestDoors = 0
    const seen = new Set<string>()
    for (const start of starts) {
      if (seen.has(cellKey(start.x, start.y))) continue
      const area = bfs(start)
      for (const k of area) seen.add(k)
      let hits = 0
      for (const k of area) if (doorKeys.has(k)) hits++
      if (hits === area.size) continue
      if (hits > bestDoors || (hits === bestDoors && area.size > best.size)) {
        best = area
        bestDoors = hits
      }
    }
    return best
  }
  const spawns = map.objects.filter((o) => o.kind === 'player_spawn')
  const area = mainArea(spawns)
  const walkable = area.size > 0 ? area : mainArea(doors)
  return walkable.has(targetKey)
}

// Off the map, or void.
const outside = (map: GameMap, x: number, y: number) =>
  (map.tiles[y]?.[x] ?? 3) === 3

// Whether any of the eight cells around a cell is outside the map. Such a cell is on the
// outline, where the map's walls go.
export function touchesOutside(map: GameMap, x: number, y: number): boolean {
  for (let dy = -1; dy <= 1; dy++)
    for (let dx = -1; dx <= 1; dx++)
      if ((dx || dy) && outside(map, x + dx, y + dy)) return true
  return false
}

// Whether floor can go on a cell: inside the outline, so it doesn't open it.
export const inOutline = (map: GameMap, x: number, y: number) =>
  !outside(map, x, y) && !touchesOutside(map, x, y)

// Paints a tile. A door goes only where it fits, and floor only inside the outline.
export function paintTile(
  map: GameMap,
  x: number,
  y: number,
  tile: Tile,
  twoRow = true,
): GameMap {
  if (map.tiles[y][x] === tile) return map
  if (tile === 2 && !doorFits(map, x, y, twoRow)) return map
  if (tile === 0 && !inOutline(map, x, y)) return map
  const tiles = map.tiles.map((row) => [...row])
  tiles[y][x] = tile
  if (tile === 0 || map.decor === undefined) return { ...map, tiles }
  return {
    ...map,
    tiles,
    decor: map.decor.filter((d) => d.x !== x || d.y !== y),
  }
}

// Erases the innermost zone covering a cell, with everything in it, or else the object on it, or
// else its animal, or else the prop covering it, or else its decor, or else its crop, or else
// the whole building covering it, or else its door, which closes to wall. Maps saved before
// animals, decor, crops, or props existed have none.
export function eraseObject(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const picked = pieceAt(map, x, y, sizes)
  if (picked.zones.length > 0) return erasePieces(map, picked)
  const i = objectAt(map, x, y)
  if (i !== -1) return { ...map, objects: map.objects.toSpliced(i, 1) }
  const a = animalAt(map, x, y)
  if (a !== -1) return { ...map, animals: map.animals!.toSpliced(a, 1) }
  const p = propAt(map, x, y, sizes)
  if (p !== -1) return { ...map, props: map.props.toSpliced(p, 1) }
  // Under a building only what is in a pen's yard shows, and goes first.
  const b = buildingAt(map, x, y)
  const decor = map.decor ?? []
  const d =
    b === -1
      ? decor.findIndex((d) => d.x === x && d.y === y)
      : decorAt(map, x, y, sizes)
  if (d !== -1) return { ...map, decor: decor.toSpliced(d, 1) }
  const crops = map.crops ?? []
  const c = crops.findIndex((c) => c.x === x && c.y === y)
  if (c !== -1 && (b === -1 || inYard(map.buildings![b], x, y)))
    return { ...map, crops: crops.toSpliced(c, 1) }
  if (b !== -1) return erasePieces(map, { ...NONE, buildings: [b] })
  // A door closes to wall.
  if (map.tiles[y][x] === 2) return paintTile(map, x, y, 1)
  return map
}
// What a click with Erase on a cell removes: a zone's kind and the cells it covers, or else,
// found by comparing the map `eraseObject` makes with this one, the kind of what goes and the
// cells it covers. A door that closes to wall is `door`. Null if the click removes nothing.
export function erasing(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): { kind: string; cells: Cell[] } | null {
  const picked = pieceAt(map, x, y, sizes)
  if (picked.zones.length > 0) {
    const zone = map.zones![zoneAt(map, x, y)]
    return { kind: zone.kind, cells: zone.cells.map(([x, y]) => ({ x, y })) }
  }
  const next = eraseObject(map, x, y, sizes)
  if (next === map) return null
  const gone = <T>(was: T[] | undefined, now: T[] | undefined): T | undefined =>
    (was ?? []).find((item) => !(now ?? []).includes(item))
  const object = gone(map.objects, next.objects)
  if (object) return { kind: object.kind, cells: [object] }
  const animal = gone(map.animals, next.animals)
  if (animal) return { kind: animal.kind, cells: [animal] }
  const prop = gone(map.props, next.props)
  if (prop) return { kind: prop.kind, cells: propCells(prop, sizes) }
  const decor = gone(map.decor, next.decor)
  if (decor) return { kind: decor.kind, cells: [decor] }
  const crop = gone(map.crops, next.crops)
  if (crop) return { kind: crop.plant, cells: [crop] }
  const building = gone(map.buildings, next.buildings)
  if (building) return { kind: building.kind, cells: cellsOf(building) }
  return { kind: 'door', cells: [{ x, y }] }
}

// Index of the decor that shows on a cell, or -1: it shows only on open floor, so a wall, door,
// or void under it (in a map saved before painting cleared it) or an object, building, or prop
// on it hides it, and so does an animal on it, in a map saved before animals kept off decor. A
// pen's yard is open floor.
export function decorAt(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): number {
  if (map.tiles[y]?.[x] !== 0) return -1
  if (objectAt(map, x, y) !== -1 || animalAt(map, x, y) !== -1) return -1
  const b = buildingAt(map, x, y)
  if (b !== -1 && !inYard(map.buildings![b], x, y)) return -1
  if (propAt(map, x, y, sizes) !== -1) return -1
  return (map.decor ?? []).findIndex((d) => d.x === x && d.y === y)
}

// Moves the decor on one cell to an open floor cell, a pen's yard too, as movePieces does.
export function moveDecor(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = decorAt(map, from.x, from.y, sizes)
  if (i === -1) return map
  return movePieces(map, { ...NONE, decor: [i] }, x - from.x, y - from.y, sizes)
}

// Paints a cell's ground. A wall inside the outline turns to floor, so a brush clears it; a
// door stays a door, and the outline's walls and the outside stay as they are. A map without
// ground is grass everywhere.
export function paintGround(
  map: GameMap,
  x: number,
  y: number,
  ground: Ground,
): GameMap {
  const open = map.tiles[y][x] === 0 || map.tiles[y][x] === 2
  if (!open && !inOutline(map, x, y)) return map
  if ((map.ground?.[y][x] ?? 0) === ground && open) return map
  const rows = map.ground ?? map.tiles.map((row) => row.map((): Ground => 0))
  const next = open ? map : paintTile(map, x, y, 0)
  return { ...next, ground: rows.with(y, rows[y].with(x, ground)) }
}

export type Reshape = 'grow' | 'shrink'

// What a Grow or Shrink made, or why it did nothing and where: the cell isn't one it changes
// (`spot`), something is on a cell it would change (`piece`), a door couldn't move with its
// edge (`door`), or the room would come apart (`split`).
type Blocked = 'spot' | 'narrow' | 'piece' | 'door' | 'split'
export type Reshaped = {
  map: GameMap
  blocked: { why: Blocked; at: Cell } | null
}

const OUT: Record<Side, [number, number]> = {
  top: [0, -1],
  bottom: [0, 1],
  left: [-1, 0],
  right: [1, 0],
}
const SIDES = Object.values(OUT)

// The cells anything stands on, by cellKey: an object, animal, building, prop, decor, or crop,
// or a zone covers.
function occupied(map: GameMap, sizes: PropSizes): Set<string> {
  const cells = new Set([
    ...indexObjects(map).keys(),
    ...indexBuildings(map).keys(),
    ...indexProps(map, sizes).keys(),
    ...(map.zones ?? []).flatMap((z) => [...zoneKeys(z)]),
  ])
  for (const { x, y } of [...(map.animals ?? []), ...map.decor, ...map.crops])
    cells.add(cellKey(x, y))
  return cells
}

// Whether a door leads out and has floor inside it.
function opens(map: GameMap, d: Cell) {
  const side = doorSide(map, d.x, d.y)
  if (!side) return false
  const [ox, oy] = OUT[side]
  return map.tiles[d.y - oy]?.[d.x - ox] === 0
}

// Whether a door is on a straight run of wall: wall on both sides along the run, facing out
// the same way, so the door's ends never cover a corner. On a two-row wall kit, a side door's
// bottom end also stays above any inner corner, whose bend is drawn into the cell above it.
function straight(map: GameMap, { x, y }: Cell, twoRow = true) {
  const sides = (cx: number, cy: number) =>
    [
      [0, -1],
      [0, 1],
      [-1, 0],
      [1, 0],
    ].map(([dx, dy]) => outside(map, cx + dx, cy + dy))
  const own = sides(x, y)
  if (own.filter(Boolean).length !== 1) return false
  const [ax, ay] = own[0] || own[1] ? [1, 0] : [0, 1]
  return [-1, 1].every((s) => {
    const [a, b] = [x + s * ax, y + s * ay]
    const along = sides(a, b)
    if (map.tiles[b]?.[a] !== 1 || !along.every((out, i) => out === own[i]))
      return false
    if (twoRow && ay === 1 && s === 1)
      return sides(a + s * ax, b + s * ay).some(Boolean)
    return true
  })
}

// Grows or shrinks the map's room over a box of cells. The map is its room and the ring of wall
// around it, as the generator's outline draws it: a cell next to the outside, diagonals too, is
// wall, and the cells inside the ring are the room. Grow takes into the room the box's cells
// joined to it, with the map's rectangle around them; Shrink takes the box's cells out. The ring
// then goes around the new room, one cell thick, so a wall no longer next to the outside joins
// the room: Shrink cuts a straight edge only 3 cells wide or more. A door follows its edge, and
// one on a straight run stays on one. A Shrink too narrow for a straight edge widens along it to
// 3 cells, around the box where it can.
export function reshape(
  given: GameMap,
  box: Box,
  how: Reshape,
  sizes: PropSizes = {},
  twoRow = true,
): Reshaped {
  const { map, blocked } = widened(given, box, how, sizes, twoRow)
  return { map, blocked }
}

// What `reshape` does, and the box it did it over.
function widened(
  given: GameMap,
  box: Box,
  how: Reshape,
  sizes: PropSizes,
  twoRow = true,
): Reshaped & { box: Box } {
  const first = { ...reshapeBox(given, box, how, sizes, twoRow), box }
  if (first.blocked?.why !== 'narrow') return first
  // Only along an edge the box touches, so a cut inside the room stays as narrow as it was.
  const edge = (dx: number, dy: number) => {
    for (let y = box.y0; y <= box.y1; y++)
      for (let x = box.x0; x <= box.x1; x++)
        if ((given.tiles[y + dy]?.[x + dx] ?? 3) !== 0) return true
    return false
  }
  const across = edge(0, -1) || edge(0, 1)
  const down = edge(-1, 0) || edge(1, 0)
  const wider: Box[] = []
  for (const shift of [1, 0, 2]) {
    if (across && box.x1 - box.x0 < 2) {
      const x0 = Math.min(box.x0, box.x1 - 2 + shift)
      if (x0 >= 0 && x0 + 2 < given.width && x0 + 2 >= box.x1)
        wider.push({ ...box, x0, x1: x0 + 2 })
    }
    if (down && box.y1 - box.y0 < 2) {
      const y0 = Math.min(box.y0, box.y1 - 2 + shift)
      if (y0 >= 0 && y0 + 2 < given.height && y0 + 2 >= box.y1)
        wider.push({ ...box, y0, y1: y0 + 2 })
    }
  }
  // Else what is in the way of a wider cut, if anything is.
  let held: (Reshaped & { box: Box }) | undefined
  for (const next of wider) {
    const tried = { ...reshapeBox(given, next, how, sizes, twoRow), box: next }
    if (!tried.blocked) return tried
    const why = tried.blocked.why
    if (!held && (why === 'piece' || why === 'door')) held = tried
  }
  return held ?? first
}

function reshapeBox(
  given: GameMap,
  box: Box,
  how: Reshape,
  sizes: PropSizes = {},
  twoRow = true,
): Reshaped {
  const map = full(given)
  const { width: w, height: h } = map
  const blocked = (why: Blocked, at: Cell = { x: box.x0, y: box.y0 }) => ({
    map: given,
    blocked: { why, at },
  })
  const key = (x: number, y: number) => y * w + x
  const cellOf = (k: number) => ({ x: k % w, y: Math.floor(k / w) })
  const inGrid = (x: number, y: number) => x >= 0 && y >= 0 && x < w && y < h
  const inBox = (x: number, y: number) =>
    x >= box.x0 && x <= box.x1 && y >= box.y0 && y <= box.y1
  const was = (x: number, y: number) => map.tiles[y]?.[x]

  const room = new Set<number>()
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++)
      if (was(x, y) !== 3 && !touchesOutside(map, x, y)) room.add(key(x, y))
  const next = new Set(room)
  if (how === 'grow') {
    // The ring around a cell has to fit in the map's rectangle.
    const fits = (x: number, y: number) =>
      inBox(x, y) && x > 0 && y > 0 && x < w - 1 && y < h - 1
    const queue = [...room]
    for (const k of queue) {
      const { x, y } = cellOf(k)
      for (const [dx, dy] of SIDES) {
        const [nx, ny] = [x + dx, y + dy]
        if (!fits(nx, ny) || next.has(key(nx, ny))) continue
        next.add(key(nx, ny))
        queue.push(key(nx, ny))
      }
    }
  } else
    for (let y = box.y0; y <= box.y1; y++)
      for (let x = box.x0; x <= box.x1; x++) next.delete(key(x, y))

  // The new room and its ring, and the room's cells inside the ring.
  const region = new Set<number>()
  for (const k of next) {
    const { x, y } = cellOf(k)
    for (let dy = -1; dy <= 1; dy++)
      for (let dx = -1; dx <= 1; dx++) region.add(key(x + dx, y + dy))
  }
  const inRegion = (x: number, y: number) =>
    inGrid(x, y) && region.has(key(x, y))
  const inner = new Set<number>()
  for (const k of region) {
    const { x, y } = cellOf(k)
    const ringed = [-1, 0, 1].every((dy) =>
      [-1, 0, 1].every((dx) => inRegion(x + dx, y + dy)),
    )
    if (ringed) inner.add(k)
  }
  if (inner.size === room.size && [...inner].every((k) => room.has(k))) {
    const cut =
      how === 'shrink' && [...room].some((k) => inBox(cellOf(k).x, cellOf(k).y))
    return blocked(cut ? 'narrow' : 'spot')
  }
  if (!inner.size) return blocked('split')
  // The room stays one piece.
  const [first] = inner
  const seen = new Set([first])
  const queue = [first]
  for (const k of queue) {
    const { x, y } = cellOf(k)
    for (const [dx, dy] of SIDES) {
      const n = key(x + dx, y + dy)
      if (!inGrid(x + dx, y + dy) || !inner.has(n) || seen.has(n)) continue
      seen.add(n)
      queue.push(n)
    }
  }
  if (seen.size !== inner.size) return blocked('split')

  // A cell the room keeps keeps its tile; one it takes in is floor.
  const tiles = map.tiles.map((row, y) =>
    row.map((tile, x): Tile => {
      const k = key(x, y)
      if (inner.has(k)) return room.has(k) ? tile : 0
      return region.has(k) ? 1 : 3
    }),
  )
  // A door goes out to the new ring when the room takes it in, and in to it when its cell goes
  // outside or the room inside it goes.
  const nextMap: GameMap = { ...map, tiles }
  const moved: [Cell, Cell, boolean][] = []
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const d = { x, y }
      if (was(x, y) !== 2) continue
      // A door that leads nowhere stays as it is.
      if (!opens(map, d)) {
        if (tiles[y][x] === 1) tiles[y][x] = 2
        continue
      }
      const [ox, oy] = OUT[doorSide(map, x, y)!]
      let [tx, ty] = [x, y]
      const edge = () =>
        tiles[ty]?.[tx] === 1 && inner.has(key(tx - ox, ty - oy))
      if (inner.has(key(tx, ty)))
        while (inner.has(key(tx, ty))) [tx, ty] = [tx + ox, ty + oy]
      else
        while (!edge()) {
          ;[tx, ty] = [tx - ox, ty - oy]
          if (!inGrid(tx, ty) || inner.has(key(tx, ty)))
            return blocked('door', d)
        }
      if (tiles[ty]?.[tx] !== 1) return blocked('door', d)
      tiles[ty][tx] = 2
      moved.push([d, { x: tx, y: ty }, straight(map, d, twoRow)])
    }
  // A door on a straight run stays on one.
  for (const [from, to, was] of moved)
    if (!opens(nextMap, to) || (was && !straight(nextMap, to, twoRow)))
      return blocked('door', from)
  let taken: Set<string> | undefined
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++)
      if (tiles[y][x] !== map.tiles[y][x] && tiles[y][x] !== 0) {
        taken ??= occupied(map, sizes)
        if (taken.has(cellKey(x, y))) return blocked('piece', { x, y })
      }
  return { map: { ...given, tiles }, blocked: null }
}

// Moves the object on one cell to an open floor cell, a pen's yard too, as movePieces does.
export function moveObject(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = objectAt(map, from.x, from.y)
  if (i === -1) return map
  return movePieces(
    map,
    { ...NONE, objects: [i] },
    x - from.x,
    y - from.y,
    sizes,
  )
}

// Moves the building covering `from` so that cell lands on (x, y), keeping its shape, as
// movePieces does, with its zone.
export function moveBuilding(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = buildingAt(map, from.x, from.y)
  if (i === -1) return map
  const piece = { ...NONE, buildings: [i] }
  return movePieces(map, piece, x - from.x, y - from.y, sizes)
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

type Cell = { x: number; y: number }

// The map with every list, as maps saved before buildings, decor, crops, or props existed lack
// some.
const full = (map: GameMap): GameMap => ({
  ...map,
  buildings: map.buildings ?? [],
  animals: map.animals ?? [],
  decor: map.decor ?? [],
  crops: map.crops ?? [],
  props: map.props ?? [],
  zones: map.zones ?? [],
})

// A box of cells, both corners included.
export type Box = { x0: number; y0: number; x1: number; y1: number }

// The box with two cells at opposite corners.
// The box a Grow or Shrink drag from `from` to `to` goes over: the cells it spans, and those a
// narrow Shrink at `from` widened to, if that cut could go, so the drag grows from what the press
// showed.
export function stretchBox(
  given: GameMap,
  from: Cell,
  to: Cell,
  how: Reshape,
  sizes: PropSizes = {},
  twoRow = true,
): Box {
  const press = widened(given, boxOf(from, from), how, sizes, twoRow)
  const start = press.blocked ? boxOf(from, from) : press.box
  const box = boxOf(from, to)
  return {
    x0: Math.min(start.x0, box.x0),
    y0: Math.min(start.y0, box.y0),
    x1: Math.max(start.x1, box.x1),
    y1: Math.max(start.y1, box.y1),
  }
}

export const boxOf = (a: Cell, b: Cell): Box => ({
  x0: Math.min(a.x, b.x),
  y0: Math.min(a.y, b.y),
  x1: Math.max(a.x, b.x),
  y1: Math.max(a.y, b.y),
})

const inBox = (box: Box, x: number, y: number) =>
  x >= box.x0 && x <= box.x1 && y >= box.y0 && y <= box.y1

// Things that move together, by index into the map's lists, and ground cells by cellKey: tilled
// ground, and any ground painted on a zone's cells.
export type Pieces = {
  objects: number[]
  buildings: number[]
  animals: number[]
  props: number[]
  decor: number[]
  crops: number[]
  tilled: string[]
  zones: number[]
}

export const NONE: Pieces = {
  objects: [],
  buildings: [],
  animals: [],
  props: [],
  decor: [],
  crops: [],
  tilled: [],
  zones: [],
}
const LISTS = [
  'objects',
  'buildings',
  'animals',
  'props',
  'decor',
  'crops',
  'tilled',
  'zones',
] as const

export const isEmpty = (p: Pieces) =>
  LISTS.every((list) => p[list].length === 0)

// Index of the animal on a cell, or -1.
export const animalAt = (map: GameMap, x: number, y: number) =>
  (map.animals ?? []).findIndex((a) => a.x === x && a.y === y)

// The pieces with the zone each of their things is in, and all of it: what is in a zone goes
// with it.
function withZones(map: GameMap, p: Pieces): Pieces {
  const things = [
    ...p.objects.map((i) => map.objects[i]),
    ...p.buildings.map((i) => map.buildings[i]),
    ...p.animals.map((i) => map.animals[i]),
    ...p.props.map((i) => map.props[i]),
    ...p.decor.map((i) => map.decor[i]),
    ...p.crops.map((i) => map.crops[i]),
  ]
  return things
    .flatMap((t) =>
      t.zone == null || p.zones.includes(t.zone) ? [] : [t.zone],
    )
    .reduce((all, z) => union(all, zonePieces(map, z)), p)
}

const isTilled = (map: GameMap, x: number, y: number) =>
  map.tiles[y]?.[x] === 0 && map.ground?.[y]?.[x] === 2

// The decor that shows: on open floor, with no object, building, or prop on its cell.
function shownDecor(map: GameMap, sizes: PropSizes): number[] {
  const objects = indexObjects(map)
  const buildings = indexBuildings(map)
  const props = indexProps(map, sizes)
  const animals = new Set(map.animals.map((a) => cellKey(a.x, a.y)))
  return map.decor.flatMap((d, i) =>
    map.tiles[d.y]?.[d.x] === 0 &&
    !objects.has(cellKey(d.x, d.y)) &&
    !animals.has(cellKey(d.x, d.y)) &&
    !(
      buildings.has(cellKey(d.x, d.y)) &&
      !inYard(map.buildings[buildings.get(cellKey(d.x, d.y))!], d.x, d.y)
    ) &&
    !props.has(cellKey(d.x, d.y))
      ? [i]
      : [],
  )
}

// Everything a box holds: the zones wholly inside it, with everything in them, and, in no zone,
// its objects, the buildings and props wholly inside it, its animals, the decor that shows, its
// crops, and its tilled floor.
export function piecesIn(
  given: GameMap,
  box: Box,
  sizes: PropSizes = {},
): Pieces {
  const map = full(given)
  const within = (list: (Cell & Zoned)[]) =>
    list.flatMap((c, i) => (c.zone == null && inBox(box, c.x, c.y) ? [i] : []))
  const zoned = new Set(map.zones.flatMap((z) => [...zoneKeys(z)]))
  const tilled = []
  for (let y = box.y0; y <= box.y1; y++)
    for (let x = box.x0; x <= box.x1; x++)
      if (isTilled(map, x, y) && !zoned.has(cellKey(x, y)))
        tilled.push(cellKey(x, y))
  const loose: Pieces = {
    objects: within(map.objects),
    buildings: within(map.buildings).filter((i) => {
      const b = map.buildings[i]
      return inBox(box, b.x + b.width - 1, b.y + b.height - 1)
    }),
    animals: within(map.animals),
    props: map.props.flatMap((p, i) =>
      p.zone == null && propCells(p, sizes).every((c) => inBox(box, c.x, c.y))
        ? [i]
        : [],
    ),
    decor: shownDecor(map, sizes).filter(
      (i) =>
        map.decor[i].zone == null && inBox(box, map.decor[i].x, map.decor[i].y),
    ),
    crops: within(map.crops),
    tilled,
    zones: [],
  }
  return map.zones
    .flatMap((z, i) =>
      zoneCells(z).every((c) => inBox(box, c.x, c.y)) ? [i] : [],
    )
    .reduce((all, z) => union(all, zonePieces(map, z)), loose)
}

// The one thing a click on a cell picks: a loose piece on the cell (object, animal, prop, decor,
// building, or crop not belonging to a zone) takes priority over any zone covering the cell so a
// piece moved or placed inside a zone can still be selected and moved back out; otherwise the
// innermost zone covering the cell, with everything in it, or else its tilled ground. Under a
// building only a pen's yard shows anything.
export function pieceAt(
  given: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): Pieces {
  const map = full(given)
  const zone = zoneAt(map, x, y)
  const inZone = (item: Zoned) => zone !== -1 && item.zone != null
  const object = objectAt(map, x, y)
  if (object !== -1)
    return inZone(map.objects[object])
      ? zonePieces(map, zone)
      : { ...NONE, objects: [object] }
  const animal = animalAt(map, x, y)
  if (animal !== -1)
    return inZone(map.animals[animal])
      ? zonePieces(map, zone)
      : { ...NONE, animals: [animal] }
  const prop = propAt(map, x, y, sizes)
  if (prop !== -1)
    return inZone(map.props[prop])
      ? zonePieces(map, zone)
      : { ...NONE, props: [prop] }
  const decor = decorAt(map, x, y, sizes)
  if (decor !== -1)
    return inZone(map.decor[decor])
      ? zonePieces(map, zone)
      : { ...NONE, decor: [decor] }
  const building = buildingAt(map, x, y)
  const inPenYard = building !== -1 && inYard(map.buildings[building], x, y)
  if (building !== -1 && !inPenYard)
    return inZone(map.buildings[building])
      ? zonePieces(map, zone)
      : { ...NONE, buildings: [building] }
  const crop = map.crops.findIndex((c) => c.x === x && c.y === y)
  if (crop !== -1)
    return inZone(map.crops[crop])
      ? zonePieces(map, zone)
      : {
          ...NONE,
          crops: [crop],
          tilled: isTilled(map, x, y) ? [cellKey(x, y)] : [],
        }
  if (zone !== -1) return zonePieces(map, zone)
  if (building !== -1) return { ...NONE, buildings: [building] }
  return {
    ...NONE,
    tilled: isTilled(map, x, y) ? [cellKey(x, y)] : [],
  }
}

export function union(a: Pieces, b: Pieces): Pieces {
  const both = (list: (typeof LISTS)[number]) => [
    ...new Set<number | string>([...a[list], ...b[list]]),
  ]
  return Object.fromEntries(LISTS.map((l) => [l, both(l)])) as Pieces
}

export function without(a: Pieces, b: Pieces): Pieces {
  const left = (list: (typeof LISTS)[number]) =>
    (a[list] as (number | string)[]).filter(
      (item) => !(b[list] as (number | string)[]).includes(item),
    )
  return Object.fromEntries(LISTS.map((l) => [l, left(l)])) as Pieces
}

export const holds = (a: Pieces, b: Pieces) =>
  !isEmpty(b) &&
  LISTS.every((list) =>
    (b[list] as (number | string)[]).every((item) =>
      (a[list] as (number | string)[]).includes(item),
    ),
  )

const cellsOf = (b: Building): Cell[] =>
  Array.from({ length: b.width * b.height }, (_, i) => ({
    x: b.x + (i % b.width),
    y: b.y + Math.floor(i / b.width),
  }))

const parse = (key: string): Cell => {
  const [x, y] = key.split(',').map(Number)
  return { x, y }
}

// The cells the pieces are on, by cellKey.
export function cellsOfPieces(
  given: GameMap,
  p: Pieces,
  sizes: PropSizes = {},
): Set<string> {
  const map = full(given)
  const cells = [
    ...p.objects.map((i) => map.objects[i]),
    ...p.buildings.flatMap((i) => cellsOf(map.buildings[i])),
    ...p.animals.map((i) => map.animals[i]),
    ...p.props.flatMap((i) => propCells(map.props[i], sizes)),
    ...p.decor.map((i) => map.decor[i]),
    ...p.crops.map((i) => map.crops[i]),
    ...p.zones.flatMap((i) => zoneCells(map.zones[i])),
  ]
  return new Set([...cells.map((c) => cellKey(c.x, c.y)), ...p.tilled])
}

// The cells the pieces would land on moved by (dx, dy), and whether each is blocked: not
// floor, or with something not moving on it. An object, building, or prop can land on decor,
// which it hides, as when it moves alone; animals, decor, crops, and tilled cells can't.
// Everything but a building or tilled ground can stand in a pen's yard, not on its fence. A
// thing in a zone moves with all of it. A zone's cells land only on open floor, with nothing else
// on them and no fence or house: each wholly in another zone, where it nests, or out of every
// zone.
export function landing(
  given: GameMap,
  picked: Pieces,
  dx: number,
  dy: number,
  sizes: PropSizes = {},
): (Cell & { blocked: boolean })[] {
  const map = full(given)
  const others = <T>(list: T[], picked: number[]) =>
    list.filter((_, i) => !picked.includes(i))
  const keys = (cells: Cell[]) => new Set(cells.map((c) => cellKey(c.x, c.y)))
  const p = withZones(map, picked)
  const taken = keys([
    ...others(map.objects, p.objects),
    ...others(map.animals, p.animals),
    ...others(map.props, p.props).flatMap((q) => propCells(q, sizes)),
    ...others(map.decor, p.decor),
    ...others(map.crops, p.crops),
  ])
  for (let y = 0; y < map.height; y++)
    for (let x = 0; x < map.width; x++)
      if (isTilled(map, x, y) && !p.tilled.includes(cellKey(x, y)))
        taken.add(cellKey(x, y))
  const staying = others(map.buildings, p.buildings)
  const built = staying.flatMap(cellsOf)
  const walls = keys(
    built.filter((c) => !staying.some((b) => inYard(b, c.x, c.y))),
  )
  const blocked = new Set([...taken, ...keys(built)])
  const fenced = new Set([...taken, ...walls])
  const still = map.zones.flatMap((_, i) => (p.zones.includes(i) ? [] : [i]))
  const stillKeys = new Map(still.map((i) => [i, zoneKeys(map.zones[i])]))
  const land = (cells: Cell[], inYards = false) =>
    cells.map(({ x: fromX, y: fromY }) => {
      const x = fromX + dx
      const y = fromY + dy
      const key = cellKey(x, y)
      return {
        x,
        y,
        blocked:
          map.tiles[y]?.[x] !== 0 || (inYards ? fenced : blocked).has(key),
      }
    })
  // A moving zone's cells: each blocked on a wall, fence, or house, on anything not moving,
  // or where a zone not moving covers it but not all of it.
  const footprint = p.zones.flatMap((z) => {
    const cells = zoneCells(map.zones[z]).map((c) => ({
      x: c.x + dx,
      y: c.y + dy,
    }))
    const nests = still.filter((i) =>
      cells.every((c) => stillKeys.get(i)!.has(cellKey(c.x, c.y))),
    )
    return cells.map(({ x, y }) => {
      const key = cellKey(x, y)
      return {
        x,
        y,
        blocked:
          map.tiles[y]?.[x] !== 0 ||
          walls.has(key) ||
          taken.has(key) ||
          still.some((i) => !nests.includes(i) && stillKeys.get(i)!.has(key)),
      }
    })
  })
  return [
    ...land(
      [
        ...p.objects.map((i) => map.objects[i]),
        ...p.props.flatMap((i) => propCells(map.props[i], sizes)),
        ...p.animals.map((i) => map.animals[i]),
        ...p.decor.map((i) => map.decor[i]),
        ...p.crops.map((i) => map.crops[i]),
      ],
      true,
    ),
    ...land([
      ...p.buildings.flatMap((i) => cellsOf(map.buildings[i])),
      // Tilled ground can't go in a pen's yard. Other ground moves with its zone's cells.
      ...p.tilled.map(parse).filter((c) => isTilled(map, c.x, c.y)),
    ]),
    ...footprint,
  ]
}

// Where the pieces can't move by (dx, dy): the first blocked cell they would land on (see
// landing), or null if they all fit.
export function blockedCell(
  given: GameMap,
  p: Pieces,
  dx: number,
  dy: number,
  sizes: PropSizes = {},
): Cell | null {
  const at = landing(given, p, dx, dy, sizes).find((c) => c.blocked)
  return at ? { x: at.x, y: at.y } : null
}

// Moves the pieces by (dx, dy), as one edit. Does nothing if any is blocked (see
// blockedCell). Tilled cells leave grass behind, a thing in a zone moves with all of it, a zone
// carries its cells, and a thing in no zone that lands in one joins it.
export function movePieces(
  given: GameMap,
  picked: Pieces,
  dx: number,
  dy: number,
  sizes: PropSizes = {},
): GameMap {
  if (isEmpty(picked) || (dx === 0 && dy === 0)) return given
  if (blockedCell(given, picked, dx, dy, sizes)) return given
  const map = full(given)
  const p = withZones(map, picked)
  const tilled = p.tilled.map(parse)
  const shift = <T extends Cell>(list: T[], picked: number[]) =>
    list.map((item, i) =>
      picked.includes(i) ? { ...item, x: item.x + dx, y: item.y + dy } : item,
    )
  const next: GameMap = {
    ...map,
    objects: shift(map.objects, p.objects),
    buildings: shift(map.buildings, p.buildings),
    animals: shift(map.animals, p.animals),
    props: shift(map.props, p.props),
    decor: shift(map.decor, p.decor),
    crops: shift(map.crops, p.crops),
    zones: map.zones.map((z, i) => {
      if (!p.zones.includes(i)) return z
      const by = (cells: [number, number][]): [number, number][] =>
        cells.map(([x, y]) => [x + dx, y + dy])
      return { ...z, cells: by(z.cells), reach: by(z.reach ?? []) }
    }),
  }
  if (tilled.length === 0) return next
  const ground = map.ground!.map((row) => [...row])
  const kept = tilled.map(({ x, y }) => ground[y][x])
  for (const { x, y } of tilled) ground[y][x] = 0
  tilled.forEach(({ x, y }, i) => (ground[y + dy][x + dx] = kept[i]))
  return { ...next, ground }
}

// Erases the pieces, as one edit, and the zones among them. Tilled cells turn back to grass.
export function erasePieces(given: GameMap, p: Pieces): GameMap {
  if (isEmpty(p)) return given
  const map = full(given)
  const keep = <T>(list: T[], picked: number[]) =>
    list.filter((_, i) => !picked.includes(i))
  const next: GameMap = {
    ...map,
    objects: keep(map.objects, p.objects),
    buildings: keep(map.buildings, p.buildings),
    animals: keep(map.animals, p.animals),
    props: keep(map.props, p.props),
    decor: keep(map.decor, p.decor),
    crops: keep(map.crops, p.crops),
  }
  if (p.tilled.length === 0) return dropZones(next, p.zones)
  const ground = map.ground!.map((row) => [...row])
  for (const { x, y } of p.tilled.map(parse)) ground[y][x] = 0
  return dropZones({ ...next, ground }, p.zones)
}

type Zone = GameMap['zones'][number]
type Zoned = { zone?: number | null }

const zoneCells = (z: Zone): Cell[] => z.cells.map(([x, y]) => ({ x, y }))
const zoneKeys = (z: Zone) => new Set(z.cells.map(([x, y]) => cellKey(x, y)))

// Index of the innermost zone covering a cell, the one with the fewest cells, or -1.
export function zoneAt(map: GameMap, x: number, y: number): number {
  let best = -1
  ;(map.zones ?? []).forEach((z, i) => {
    if (!z.cells.some(([cx, cy]) => cx === x && cy === y)) return
    if (best === -1 || z.cells.length < map.zones[best].cells.length) best = i
  })
  return best
}

// A zone and everything in it: the zones within its cells, what is in each of them, and the
// ground on its cells, but for ground the zone around it also lies on, as a plaza's paving.
export function zonePieces(given: GameMap, z: number): Pieces {
  const map = full(given)
  const own = zoneKeys(map.zones[z])
  const zones = map.zones.flatMap((other, i) =>
    other.cells.every(([x, y]) => own.has(cellKey(x, y))) ? [i] : [],
  )
  const groundAt = ([x, y]: [number, number]) => map.ground?.[y]?.[x] ?? 0
  const around = map.zones
    .filter(
      (other, i) =>
        !zones.includes(i) &&
        map.zones[z].cells.every(([x, y]) =>
          zoneKeys(other).has(cellKey(x, y)),
        ),
    )
    .sort((a, b) => a.cells.length - b.cells.length)[0]
  // The ground on its own cells, not those of the zones in it, this one among them.
  const aroundKeys = around ? zoneKeys(around) : new Set<string>()
  const nested = new Set(
    map.zones
      .filter(
        (other) =>
          other !== around &&
          other.cells.every(([x, y]) => aroundKeys.has(cellKey(x, y))),
      )
      .flatMap((other) => other.cells.map(([x, y]) => cellKey(x, y))),
  )
  const aroundGround = new Set(
    (around?.cells ?? [])
      .filter(([x, y]) => !nested.has(cellKey(x, y)))
      .map(groundAt),
  )
  const inZone = (list: Zoned[]) =>
    list.flatMap((t, i) =>
      t.zone != null && zones.includes(t.zone) ? [i] : [],
    )
  return {
    objects: inZone(map.objects),
    buildings: inZone(map.buildings),
    animals: inZone(map.animals),
    props: inZone(map.props),
    decor: inZone(map.decor),
    crops: inZone(map.crops),
    tilled: map.zones[z].cells.flatMap(([x, y]) =>
      map.tiles[y]?.[x] === 0 &&
      groundAt([x, y]) !== 0 &&
      !aroundGround.has(groundAt([x, y]))
        ? [cellKey(x, y)]
        : [],
    ),
    zones,
  }
}

// The map without some of its zones, the rest renumbered. What was in them is in no zone.
function dropZones(map: GameMap, gone: number[]): GameMap {
  if (gone.length === 0) return map
  const index = new Map<number, number>()
  map.zones.forEach((_, i) => {
    if (!gone.includes(i)) index.set(i, index.size)
  })
  const renumber = <T extends Zoned>(list: T[]) =>
    list.map((t) =>
      t.zone == null || index.get(t.zone) === t.zone
        ? t
        : { ...t, zone: index.get(t.zone) ?? null },
    )
  return {
    ...map,
    zones: map.zones.filter((_, i) => index.has(i)),
    objects: renumber(map.objects),
    buildings: renumber(map.buildings),
    animals: renumber(map.animals),
    props: renumber(map.props),
    decor: renumber(map.decor),
    crops: renumber(map.crops),
  }
}

// Whether the pieces hold a zone, which ungroup can break.
export const holdsZone = (p: Pieces) => p.zones.length > 0

// Ungroup: the outermost zones among the pieces go, and everything in them, buildings too, is
// on its own. The zones within them stay zones.
export function ungroup(given: GameMap, p: Pieces): GameMap {
  if (!holdsZone(p)) return given
  const map = full(given)
  const keys = map.zones.map(zoneKeys)
  const within = (a: number, b: number) =>
    a !== b &&
    keys[a].size < keys[b].size &&
    [...keys[a]].every((k) => keys[b].has(k))
  const outer = p.zones.filter((a) => !p.zones.some((b) => within(a, b)))
  return dropZones(map, outer)
}

// The building a placeable makes with its top-left cell at (x, y), at a size, its door (a pen's
// gate) in the middle of its bottom row.
export function newBuilding(
  p: Placeable,
  x: number,
  y: number,
  [width, height]: [number, number] = p.size,
): Building {
  const kind = p.kind as Building['kind']
  return { kind, x, y, width, height, door: Math.floor(width / 2) }
}

// A zone placeable at a size it has no layout for yet: a box of cells with nothing in it, which
// shows where it would go.
export function zoneBox(p: Placeable, [width, height]: [number, number]) {
  // A rounded zone leaves out its box's corners once it is 3 by 3 or more, as the generator
  // lays it out.
  const corner = (x: number, y: number) =>
    p.shape === 'rounded' &&
    Math.min(width, height) >= 3 &&
    (x === 0 || x === width - 1) &&
    (y === 0 || y === height - 1)
  const cells = Array.from(
    { length: width * height },
    (_, i): [number, number] => [i % width, Math.floor(i / width)],
  ).filter(([x, y]) => !corner(x, y))
  const layout: GameMap = {
    width,
    height,
    boundary: 'wall',
    tiles: Array.from({ length: height }, () => Array<Tile>(width).fill(0)),
    objects: [],
    buildings: [],
    animals: [],
    crops: [],
    decor: [],
    props: [],
    zones: [{ kind: p.kind, cells, reach: [] }],
  }
  return { ...p, size: [width, height], layout } satisfies Placeable
}

// Whether a placeable can be sized by a drag: a building, or a zone with sizes it may take.
export const sizable = (p: Placeable | null) =>
  p?.layer === 'building' || (p?.layer === 'zone' && !!p.smallest)

// Where a building goes for a drag from one cell to another: the box they span, clamped to the
// smallest and largest size it allows, growing from `from` toward `to`.
export function sizedBox(
  p: Placeable,
  from: Cell,
  to: Cell,
): Cell & { size: [number, number] } {
  const [minW, minH] = p.smallest ?? p.size
  const [maxW, maxH] = p.largest ?? p.size
  const clamp = (n: number, lo: number, hi: number) =>
    Math.min(hi, Math.max(lo, n))
  const w = clamp(Math.abs(to.x - from.x) + 1, minW, maxW)
  const h = clamp(Math.abs(to.y - from.y) + 1, minH, maxH)
  return {
    x: to.x < from.x ? from.x - w + 1 : from.x,
    y: to.y < from.y ? from.y - h + 1 : from.y,
    size: [w, h],
  }
}

// The map with a placeable added, its top-left cell at (x, y), and the cells it would cover,
// each blocked as a moved piece would be (see landing): an object, building, or prop can cover
// decor, decor can't. A building takes `size`, or its default. A zone lays out its own map from
// (x, y), its zones new. A thing in no zone placed in one joins it.
export function placing(
  given: GameMap,
  p: Placeable,
  x: number,
  y: number,
  sizes: PropSizes = {},
  size: [number, number] = p.size,
): { next: GameMap; cells: (Cell & { blocked: boolean })[] } {
  const map = full(given)
  const add = (next: GameMap, piece: Pieces, with_: PropSizes = sizes) => ({
    next,
    cells: landing(next, piece, 0, 0, with_),
  })
  switch (p.layer) {
    case 'object':
      return add(
        {
          ...map,
          objects: [
            ...map.objects,
            p.variant
              ? { kind: p.kind as ObjectKind, x, y, variant: p.variant }
              : { kind: p.kind as ObjectKind, x, y },
          ],
        },
        { ...NONE, objects: [map.objects.length] },
      )
    case 'building': {
      // A building that is a zone, as a pen with its yard is, covers its cells.
      const zone = p.zone ? map.zones.length : null
      const b = p.zone
        ? { ...newBuilding(p, x, y, size), zone }
        : newBuilding(p, x, y, size)
      const cells = cellsOf(b).map((c): [number, number] => [c.x, c.y])
      return add(
        {
          ...map,
          buildings: [...map.buildings, b],
          zones: p.zone
            ? [...map.zones, { kind: p.zone, cells, reach: [] }]
            : map.zones,
        },
        {
          ...NONE,
          buildings: [map.buildings.length],
          zones: zone == null ? [] : [zone],
        },
      )
    }
    case 'prop':
      return add(
        {
          ...map,
          props: [...map.props, { kind: p.kind as Prop['kind'], x, y }],
        },
        { ...NONE, props: [map.props.length] },
        { ...sizes, [p.kind]: p.size },
      )
    case 'zone': {
      const layout = full(p.layout!)
      const base = map.zones.length
      const moved = <T extends Cell & Zoned>(list: T[]) =>
        list.map((t) => ({
          ...t,
          x: t.x + x,
          y: t.y + y,
          zone: t.zone == null ? null : t.zone + base,
        }))
      const by = (cells: [number, number][]): [number, number][] =>
        cells.map(([cx, cy]) => [cx + x, cy + y])
      // The ground the zone lays on its cells, such as tilled rows or paving.
      const painted = layout.zones[0].cells
        .map(([cx, cy]) => ({
          x: cx + x,
          y: cy + y,
          ground: layout.ground?.[cy]?.[cx] ?? 0,
        }))
        .filter((c) => c.ground !== 0 && map.tiles[c.y]?.[c.x] !== undefined)
      // Tilled ground already there is no zone's to take or pave over.
      const tilledAlready = painted.filter((c) => isTilled(map, c.x, c.y))
      const rows =
        map.ground ?? map.tiles.map((row) => row.map((): Ground => 0))
      const ground = painted.length
        ? rows.map((row, cy) =>
            row.map(
              (g, cx): Ground =>
                painted.find((c) => c.x === cx && c.y === cy)?.ground ?? g,
            ),
          )
        : map.ground
      const after = <T>(list: T[], added: unknown[]) =>
        added.map((_, i) => list.length + i)
      const placed = add(
        {
          ...map,
          ground,
          objects: [...map.objects, ...moved(layout.objects)],
          buildings: [...map.buildings, ...moved(layout.buildings)],
          animals: [...map.animals, ...moved(layout.animals)],
          props: [...map.props, ...moved(layout.props)],
          decor: [...map.decor, ...moved(layout.decor)],
          crops: [...map.crops, ...moved(layout.crops)],
          zones: [
            ...map.zones,
            ...layout.zones.map((z) => ({
              kind: z.kind,
              cells: by(z.cells),
              reach: by(z.reach ?? []),
            })),
          ],
        },
        {
          objects: after(map.objects, layout.objects),
          buildings: after(map.buildings, layout.buildings),
          animals: after(map.animals, layout.animals),
          props: after(map.props, layout.props),
          decor: after(map.decor, layout.decor),
          crops: after(map.crops, layout.crops),
          tilled: painted.map((c) => cellKey(c.x, c.y)),
          zones: after(map.zones, layout.zones),
        },
      )
      return {
        ...placed,
        cells: [
          ...placed.cells,
          ...tilledAlready.map(({ x, y }) => ({ x, y, blocked: true })),
        ],
      }
    }
    case 'decor':
      return add(
        {
          ...map,
          decor: [...map.decor, { kind: p.kind as Decor['kind'], x, y }],
        },
        { ...NONE, decor: [map.decor.length] },
      )
    case 'animal':
      return add(
        {
          ...map,
          animals: [...map.animals, { kind: p.kind as AnimalKind, x, y }],
        },
        { ...NONE, animals: [map.animals.length] },
      )
  }
}

// Places a placeable with its top-left cell at (x, y). Does nothing if any cell it would cover
// is blocked (see placing).
export function placePiece(
  given: GameMap,
  p: Placeable,
  x: number,
  y: number,
  sizes: PropSizes = {},
  size?: [number, number],
): GameMap {
  const { next, cells } = placing(given, p, x, y, sizes, size)
  return cells.some((c) => c.blocked) ? given : next
}
