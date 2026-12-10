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

// Whether a door can go on a cell: where it leads out, on a straight run of wall, as the
// generator puts doors, so its ends never cover a corner, and not two cells from another door
// along the run, whose end would cover the same wall.
export function doorFits(map: GameMap, x: number, y: number): boolean {
  const side = doorSide(map, x, y)
  if (!side || !straight(map, { x, y })) return false
  const [ax, ay] = side === 'top' || side === 'bottom' ? [2, 0] : [0, 2]
  return [-1, 1].every((s) => map.tiles[y + s * ay]?.[x + s * ax] !== 2)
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
): GameMap {
  if (map.tiles[y][x] === tile) return map
  if (tile === 2 && !doorFits(map, x, y)) return map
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

// Places an object, replacing any object already on the cell. Does nothing on a prop.
export function placeObject(
  map: GameMap,
  x: number,
  y: number,
  kind: ObjectKind,
  sizes: PropSizes = {},
): GameMap {
  if (propAt(map, x, y, sizes) !== -1) return map
  const i = objectAt(map, x, y)
  if (i === -1) return { ...map, objects: [...map.objects, { kind, x, y }] }
  if (map.objects[i].kind === kind) return map
  return { ...map, objects: map.objects.with(i, { kind, x, y }) }
}

// Erases the object on a cell, or else its animal, or else the prop covering it, with its set's
// other props, or else its
// decor, or else its crop, or else the whole building covering it, or else its door, which
// closes to wall. Maps saved before animals,
// decor, crops, or props existed have none.
export function eraseObject(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = objectAt(map, x, y)
  if (i !== -1) return { ...map, objects: map.objects.toSpliced(i, 1) }
  const a = animalAt(map, x, y)
  if (a !== -1) return { ...map, animals: map.animals!.toSpliced(a, 1) }
  const p = propAt(map, x, y, sizes)
  if (p !== -1) return erasePieces(map, { ...NONE, props: setOf(map, p) })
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
// What a click with Erase on a cell removes, found by comparing the map `eraseObject` makes
// with this one: its kind (a set's, for its props) and the cells it covers. A door that closes to wall is `door`. Null
// if the click removes nothing.
export function erasing(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): { kind: string; cells: Cell[] } | null {
  const next = eraseObject(map, x, y, sizes)
  if (next === map) return null
  const gone = <T>(was: T[] | undefined, now: T[] | undefined): T | undefined =>
    (was ?? []).find((item) => !(now ?? []).includes(item))
  const object = gone(map.objects, next.objects)
  if (object) return { kind: object.kind, cells: [object] }
  const animal = gone(map.animals, next.animals)
  if (animal) return { kind: animal.kind, cells: [animal] }
  // Erasing a set renumbers the sets after it, so props are matched by where they stand.
  const props = (map.props ?? []).filter(
    (p) =>
      !(next.props ?? []).some(
        (q) => q.kind === p.kind && q.x === p.x && q.y === p.y,
      ),
  )
  if (props.length > 0) {
    const set = props[0].set
    const kind = set == null ? props[0].kind : map.sets![set].kind
    return { kind, cells: props.flatMap((p) => propCells(p, sizes)) }
  }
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

// Moves the decor on one cell to an open floor cell, a pen's yard too. Does nothing if the
// target has an object, an animal, a building, a prop, or decor of its own.
export function moveDecor(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = decorAt(map, from.x, from.y, sizes)
  const decor = map.decor ?? []
  const b = buildingAt(map, x, y)
  if (
    i === -1 ||
    map.tiles[y]?.[x] !== 0 ||
    objectAt(map, x, y) !== -1 ||
    animalAt(map, x, y) !== -1 ||
    (b !== -1 && !inYard(map.buildings![b], x, y)) ||
    propAt(map, x, y, sizes) !== -1 ||
    decor.some((d) => d.x === x && d.y === y)
  )
    return map
  return { ...map, decor: decor.with(i, { ...decor[i], x, y }) }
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

// The cells anything stands on, by cellKey: an object, animal, building, prop, decor, or crop.
function occupied(map: GameMap, sizes: PropSizes): Set<string> {
  const cells = new Set([
    ...indexObjects(map).keys(),
    ...indexBuildings(map).keys(),
    ...indexProps(map, sizes).keys(),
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

// Whether a door is on a straight run of wall, where the generator puts doors: wall on both
// sides along the run, facing out the same way, so the door's ends never cover a corner, and
// the wall past each end no inner corner, whose bend a two-row wall draws into the cell above.
function straight(map: GameMap, { x, y }: Cell) {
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
    return (
      map.tiles[b]?.[a] === 1 &&
      along.every((out, i) => out === own[i]) &&
      sides(a + s * ax, b + s * ay).some(Boolean)
    )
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
): Reshaped {
  const { map, blocked } = widened(given, box, how, sizes)
  return { map, blocked }
}

// What `reshape` does, and the box it did it over.
function widened(
  given: GameMap,
  box: Box,
  how: Reshape,
  sizes: PropSizes,
): Reshaped & { box: Box } {
  const first = { ...reshapeBox(given, box, how, sizes), box }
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
    const tried = { ...reshapeBox(given, next, how, sizes), box: next }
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
      moved.push([d, { x: tx, y: ty }, straight(map, d)])
    }
  // A door on a straight run stays on one.
  for (const [from, to, was] of moved)
    if (!opens(nextMap, to) || (was && !straight(nextMap, to)))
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

// Moves the object on one cell to an empty cell. Does nothing if the target has an object or
// a prop.
export function moveObject(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = objectAt(map, from.x, from.y)
  if (i === -1 || objectAt(map, x, y) !== -1 || animalAt(map, x, y) !== -1)
    return map
  if (propAt(map, x, y, sizes) !== -1) return map
  return { ...map, objects: map.objects.with(i, { ...map.objects[i], x, y }) }
}

// Moves the building covering `from` so that cell lands on (x, y), keeping its shape, as
// movePieces does: a pen carries everything in its yard.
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
): Box {
  const press = widened(given, boxOf(from, from), how, sizes)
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

// Things that move together, by index into the map's lists, and tilled cells by cellKey.
export type Pieces = {
  objects: number[]
  buildings: number[]
  animals: number[]
  props: number[]
  decor: number[]
  crops: number[]
  tilled: string[]
}

export const NONE: Pieces = {
  objects: [],
  buildings: [],
  animals: [],
  props: [],
  decor: [],
  crops: [],
  tilled: [],
}
const LISTS = [
  'objects',
  'buildings',
  'animals',
  'props',
  'decor',
  'crops',
  'tilled',
] as const

export const isEmpty = (p: Pieces) =>
  LISTS.every((list) => p[list].length === 0)

// Index of the animal on a cell, or -1.
export const animalAt = (map: GameMap, x: number, y: number) =>
  (map.animals ?? []).findIndex((a) => a.x === x && a.y === y)

// The pieces, with everything in the yards of their pens, which a pen carries.
function carried(map: GameMap, p: Pieces, sizes: PropSizes = {}): Pieces {
  const pens = p.buildings.map((i) => map.buildings[i])
  if (!pens.some((b) => b.kind === 'pen')) return p
  const inside = (c: Cell) => pens.some((b) => inYard(b, c.x, c.y))
  const add = <T>(list: T[], picked: number[], cells: (item: T) => Cell[]) => [
    ...picked,
    ...list.flatMap((item, i) =>
      !picked.includes(i) && cells(item).every(inside) ? [i] : [],
    ),
  ]
  const one = (c: Cell) => [c]
  const tilled = pens
    .flatMap(cellsOf)
    .filter((c) => inside(c) && isTilled(map, c.x, c.y))
    .map((c) => cellKey(c.x, c.y))
  return {
    objects: add(map.objects, p.objects, one),
    buildings: p.buildings,
    animals: add(map.animals, p.animals, one),
    props: add(map.props, p.props, (q) => propCells(q, sizes)),
    decor: add(map.decor, p.decor, one),
    crops: add(map.crops, p.crops, one),
    tilled: [...new Set([...p.tilled, ...tilled])],
  }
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

// Everything a box holds: its objects, the buildings and props wholly inside it (a set's props
// only with all of the set), its animals,
// the decor that shows, its crops, and its tilled floor.
export function piecesIn(
  given: GameMap,
  box: Box,
  sizes: PropSizes = {},
): Pieces {
  const map = full(given)
  const within = (list: Cell[]) =>
    list.flatMap((c, i) => (inBox(box, c.x, c.y) ? [i] : []))
  const tilled = []
  for (let y = box.y0; y <= box.y1; y++)
    for (let x = box.x0; x <= box.x1; x++)
      if (isTilled(map, x, y)) tilled.push(cellKey(x, y))
  return {
    objects: within(map.objects),
    buildings: within(map.buildings).filter((i) => {
      const b = map.buildings[i]
      return inBox(box, b.x + b.width - 1, b.y + b.height - 1)
    }),
    animals: within(map.animals),
    props: map.props.flatMap((_, i) =>
      setOf(map, i).every((j) =>
        propCells(map.props[j], sizes).every((c) => inBox(box, c.x, c.y)),
      )
        ? [i]
        : [],
    ),
    decor: shownDecor(map, sizes).filter((i) =>
      inBox(box, map.decor[i].x, map.decor[i].y),
    ),
    crops: within(map.crops),
    tilled,
  }
}

// The one thing a click on a cell picks: its object, or else its animal, or else the prop
// covering it, with its set's other props, or else its decor, or else its crop with its tilled ground, or else the building
// covering it, or else its tilled ground. Under a building only a pen's yard shows anything.
export function pieceAt(
  given: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): Pieces {
  const map = full(given)
  const object = objectAt(map, x, y)
  if (object !== -1) return { ...NONE, objects: [object] }
  const animal = animalAt(map, x, y)
  if (animal !== -1) return { ...NONE, animals: [animal] }
  const prop = propAt(map, x, y, sizes)
  if (prop !== -1) return { ...NONE, props: setOf(map, prop) }
  const decor = decorAt(map, x, y, sizes)
  if (decor !== -1) return { ...NONE, decor: [decor] }
  const building = buildingAt(map, x, y)
  const crop = map.crops.findIndex((c) => c.x === x && c.y === y)
  const shows = building === -1 || inYard(map.buildings[building], x, y)
  if (building !== -1 && (crop === -1 || !shows))
    return { ...NONE, buildings: [building] }
  return {
    ...NONE,
    crops: crop === -1 ? [] : [crop],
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
  ]
  return new Set([...cells.map((c) => cellKey(c.x, c.y)), ...p.tilled])
}

// The cells the pieces would land on moved by (dx, dy), and whether each is blocked: not
// floor, or with something not moving on it. An object, building, or prop can land on decor,
// which it hides, as when it moves alone; animals, decor, crops, and tilled cells can't.
// Everything but a building or tilled ground can stand in a pen's yard, not on its fence, and a
// pen carries everything in its yard.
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
  // A placed piece doesn't move, so a new pen carries nothing and can't enclose anything.
  const p = dx === 0 && dy === 0 ? picked : carried(map, picked, sizes)
  const taken = keys([
    ...others(map.objects, p.objects),
    ...others(map.animals, p.animals),
    ...others(map.props, p.props).flatMap((q) => propCells(q, sizes)),
    ...others(map.crops, p.crops),
  ])
  for (let y = 0; y < map.height; y++)
    for (let x = 0; x < map.width; x++)
      if (isTilled(map, x, y) && !p.tilled.includes(cellKey(x, y)))
        taken.add(cellKey(x, y))
  const staying = others(map.buildings, p.buildings)
  const built = staying.flatMap(cellsOf)
  const blocked = new Set([...taken, ...keys(built)])
  const fenced = new Set([
    ...taken,
    ...keys(built.filter((c) => !staying.some((b) => inYard(b, c.x, c.y)))),
  ])
  const covered = keys(others(map.decor, p.decor))
  // A set's box, with the cells between its props, which no house or fence crosses: a set goes
  // only all in a yard or all out of it.
  const box = (set: number) => {
    const cells = map.props
      .filter((q) => q.set === set)
      .flatMap((q) => propCells(q, sizes))
    const xs = cells.map((c) => c.x)
    const ys = cells.map((c) => c.y)
    const out: Cell[] = []
    for (let y = Math.min(...ys); y <= Math.max(...ys); y++)
      for (let x = Math.min(...xs); x <= Math.max(...xs); x++)
        out.push({ x, y })
    return out
  }
  const moving = [...new Set(p.props.flatMap((i) => map.props[i].set ?? []))]
  const boxed = keys(
    (map.sets ?? []).flatMap((_, s) => (moving.includes(s) ? [] : box(s))),
  )
  const walls = keys(
    built.filter((c) => !staying.some((b) => inYard(b, c.x, c.y))),
  )
  const land = (
    cells: Cell[],
    onDecor: boolean,
    inYards = false,
    also: Set<string> = new Set(),
  ) =>
    cells.map(({ x: fromX, y: fromY }) => {
      const x = fromX + dx
      const y = fromY + dy
      const key = cellKey(x, y)
      return {
        x,
        y,
        blocked:
          map.tiles[y]?.[x] !== 0 ||
          (inYards ? fenced : blocked).has(key) ||
          also.has(key) ||
          (!onDecor && covered.has(key)),
      }
    })
  return [
    ...land(
      [
        ...p.objects.map((i) => map.objects[i]),
        ...p.props.flatMap((i) => propCells(map.props[i], sizes)),
      ],
      true,
      true,
    ),
    ...land(
      p.buildings.flatMap((i) => cellsOf(map.buildings[i])),
      true,
      false,
      boxed,
    ),
    ...moving
      .flatMap(box)
      .flatMap(({ x, y }) =>
        walls.has(cellKey(x + dx, y + dy))
          ? [{ x: x + dx, y: y + dy, blocked: true }]
          : [],
      ),
    ...land(
      [
        ...p.animals.map((i) => map.animals[i]),
        ...p.decor.map((i) => map.decor[i]),
        ...p.crops.map((i) => map.crops[i]),
      ],
      false,
      true,
    ),
    ...land(p.tilled.map(parse), false),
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
// blockedCell). Tilled cells leave grass behind, and a pen carries everything in its yard.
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
  const p = carried(map, picked, sizes)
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
  }
  if (tilled.length === 0) return next
  const ground = map.ground!.map((row) => [...row])
  for (const { x, y } of tilled) ground[y][x] = 0
  for (const { x, y } of tilled) ground[y + dy][x + dx] = 2
  return { ...next, ground }
}

// Erases the pieces, as one edit. Tilled cells turn back to grass.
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
  if (p.tilled.length === 0) return tidySets(next)
  const ground = map.ground!.map((row) => [...row])
  for (const { x, y } of p.tilled.map(parse)) ground[y][x] = 0
  return tidySets({ ...next, ground })
}

// The props in the set the prop at index `i` is in, by index, or just it if it is in none.
export function setOf(map: GameMap, i: number): number[] {
  const set = map.props?.[i]?.set
  if (set == null) return [i]
  return map.props.flatMap((p, j) => (p.set === set ? [j] : []))
}

// The map without the sets that have no props left, the rest renumbered, as the map keeps a
// set only while it has props.
function tidySets(map: GameMap): GameMap {
  const sets = map.sets ?? []
  const kept = sets.flatMap((_, i) =>
    map.props.some((p) => p.set === i) ? [i] : [],
  )
  if (kept.length === sets.length) return map
  const index = new Map(kept.map((old, i) => [old, i]))
  return {
    ...map,
    sets: kept.map((i) => sets[i]),
    props: map.props.map((p) =>
      p.set == null || index.get(p.set) === p.set
        ? p
        : { ...p, set: index.get(p.set) },
    ),
  }
}

// Whether the pieces hold a prop in a set, which Ungroup can break up.
export const holdsSet = (map: GameMap, p: Pieces) =>
  p.props.some((i) => map.props?.[i]?.set != null)

// Ungroup: the sets the pieces' props are in break up, each of their props on its own.
export function ungroup(given: GameMap, p: Pieces): GameMap {
  if (!holdsSet(given, p)) return given
  const map = full(given)
  const sets = new Set(p.props.map((i) => map.props[i].set))
  return tidySets({
    ...map,
    props: map.props.map((q) =>
      q.set != null && sets.has(q.set) ? { ...q, set: null } : q,
    ),
  })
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
// decor, decor can't. A building takes `size`, or its default. A set lays out its props from
// (x, y), in a new set.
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
          objects: [...map.objects, { kind: p.kind as ObjectKind, x, y }],
        },
        { ...NONE, objects: [map.objects.length] },
      )
    case 'building':
      return add(
        { ...map, buildings: [...map.buildings, newBuilding(p, x, y, size)] },
        { ...NONE, buildings: [map.buildings.length] },
      )
    case 'prop':
      return add(
        {
          ...map,
          props: [...map.props, { kind: p.kind as Prop['kind'], x, y }],
        },
        { ...NONE, props: [map.props.length] },
        { ...sizes, [p.kind]: p.size },
      )
    case 'set': {
      const set = (map.sets ?? []).length
      const props = (p.pieces ?? []).map((q) => ({
        kind: q.kind,
        x: x + q.x,
        y: y + q.y,
        set,
      }))
      return add(
        {
          ...map,
          props: [...map.props, ...props],
          sets: [...(map.sets ?? []), { kind: p.kind }],
        },
        { ...NONE, props: props.map((_, i) => map.props.length + i) },
      )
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
