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

// Paints a tile. A door goes only where it leads out.
export function paintTile(
  map: GameMap,
  x: number,
  y: number,
  tile: Tile,
): GameMap {
  if (map.tiles[y][x] === tile) return map
  if (tile === 2 && !atEdge(map, x, y)) return map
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

// Erases the object on a cell, or else its animal, or else the whole building or prop covering
// it, or else its decor, or else its crop. Maps saved before decor, crops, or props existed have none.
export function eraseObject(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = objectAt(map, x, y)
  if (i !== -1) return { ...map, objects: map.objects.toSpliced(i, 1) }
  const animal = animalAt(map, x, y)
  if (animal) return erasePieces(map, { ...NONE, animals: [animal] })
  const b = buildingAt(map, x, y)
  if (b !== -1) return { ...map, buildings: map.buildings.toSpliced(b, 1) }
  const p = propAt(map, x, y, sizes)
  if (p !== -1) return { ...map, props: map.props.toSpliced(p, 1) }
  const decor = map.decor ?? []
  const d = decor.findIndex((d) => d.x === x && d.y === y)
  if (d !== -1) return { ...map, decor: decor.toSpliced(d, 1) }
  const crops = map.crops ?? []
  const c = crops.findIndex((c) => c.x === x && c.y === y)
  if (c !== -1) return { ...map, crops: crops.toSpliced(c, 1) }
  return map
}

// Index of the decor that shows on a cell, or -1: it shows only on open floor, so a wall, door,
// or void under it (in a map saved before painting cleared it) or an object, building, or prop
// on it hides it.
export function decorAt(
  map: GameMap,
  x: number,
  y: number,
  sizes: PropSizes = {},
): number {
  if (map.tiles[y]?.[x] !== 0) return -1
  if (objectAt(map, x, y) !== -1 || buildingAt(map, x, y) !== -1) return -1
  if (propAt(map, x, y, sizes) !== -1) return -1
  return (map.decor ?? []).findIndex((d) => d.x === x && d.y === y)
}

// Moves the decor on one cell to an open floor cell. Does nothing if the target has an object,
// a building, a prop, or decor of its own.
export function moveDecor(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = decorAt(map, from.x, from.y, sizes)
  const decor = map.decor ?? []
  if (
    i === -1 ||
    map.tiles[y]?.[x] !== 0 ||
    objectAt(map, x, y) !== -1 ||
    buildingAt(map, x, y) !== -1 ||
    propAt(map, x, y, sizes) !== -1 ||
    decor.some((d) => d.x === x && d.y === y)
  )
    return map
  return { ...map, decor: decor.with(i, { ...decor[i], x, y }) }
}

// Paints a cell's ground. A wall or void cell turns to floor, so a brush clears a wall; a door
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
  if (i === -1 || objectAt(map, x, y) !== -1) return map
  if (propAt(map, x, y, sizes) !== -1) return map
  return { ...map, objects: map.objects.with(i, { ...map.objects[i], x, y }) }
}

// Moves the building covering `from` so that cell lands on (x, y), keeping its shape. Does
// nothing if it would leave the map or cover anything but floor: an object, a prop, or another
// building.
export function moveBuilding(
  map: GameMap,
  from: { x: number; y: number },
  x: number,
  y: number,
  sizes: PropSizes = {},
): GameMap {
  const i = buildingAt(map, from.x, from.y)
  if (i === -1) return map
  const b = map.buildings[i]
  const moved = { ...b, x: b.x + x - from.x, y: b.y + y - from.y }
  if (moved.x === b.x && moved.y === b.y) return map
  const objects = indexObjects(map)
  const props = indexProps(map, sizes)
  const others = indexBuildings({
    ...map,
    buildings: map.buildings.toSpliced(i, 1),
  })
  for (let cy = moved.y; cy < moved.y + moved.height; cy++)
    for (let cx = moved.x; cx < moved.x + moved.width; cx++) {
      const key = cellKey(cx, cy)
      if (
        map.tiles[cy]?.[cx] !== 0 ||
        objects.has(key) ||
        others.has(key) ||
        props.has(key)
      )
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

type Cell = { x: number; y: number }

// The map with every list, as maps saved before buildings, decor, crops, or props existed lack
// some.
const full = (map: GameMap): GameMap => ({
  ...map,
  buildings: map.buildings ?? [],
  decor: map.decor ?? [],
  crops: map.crops ?? [],
  props: map.props ?? [],
})

// A box of cells, both corners included.
export type Box = { x0: number; y0: number; x1: number; y1: number }

// The box with two cells at opposite corners.
export const boxOf = (a: Cell, b: Cell): Box => ({
  x0: Math.min(a.x, b.x),
  y0: Math.min(a.y, b.y),
  x1: Math.max(a.x, b.x),
  y1: Math.max(a.y, b.y),
})

const inBox = (box: Box, x: number, y: number) =>
  x >= box.x0 && x <= box.x1 && y >= box.y0 && y <= box.y1

// Things that move together, by index into the map's lists, animals by animalKey, and tilled
// cells by cellKey.
export type Pieces = {
  objects: number[]
  buildings: number[]
  animals: string[]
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

// An animal by its pen's index and its index in the pen.
const animalKey = (pen: number, i: number) => `${pen}:${i}`
const parseAnimal = (key: string) => key.split(':').map(Number)

// The cell an animal stands on.
function animalCell(map: GameMap, key: string): Cell {
  const [pen, i] = parseAnimal(key)
  const b = map.buildings[pen]
  return { x: b.x + b.animals[i].dx, y: b.y + b.animals[i].dy }
}

// The animal on a cell, by animalKey, or null.
export function animalAt(given: GameMap, x: number, y: number): string | null {
  const map = full(given)
  for (const [pen, b] of map.buildings.entries()) {
    const i = b.animals.findIndex((a) => b.x + a.dx === x && b.y + a.dy === y)
    if (i !== -1) return animalKey(pen, i)
  }
  return null
}

// The kind of the animal with a key.
export function animalKind(map: GameMap, key: string): string {
  const [pen, i] = parseAnimal(key)
  return full(map).buildings[pen].animals[i].kind
}

// The animals that move or go on their own, not with a pen that does too.
const loose = (p: Pieces) =>
  p.animals.filter((key) => !p.buildings.includes(parseAnimal(key)[0]))

const isTilled = (map: GameMap, x: number, y: number) =>
  map.tiles[y]?.[x] === 0 && map.ground?.[y]?.[x] === 2

// The decor that shows: on open floor, with no object, building, or prop on its cell.
function shownDecor(map: GameMap, sizes: PropSizes): number[] {
  const objects = indexObjects(map)
  const buildings = indexBuildings(map)
  const props = indexProps(map, sizes)
  return map.decor.flatMap((d, i) =>
    map.tiles[d.y]?.[d.x] === 0 &&
    !objects.has(cellKey(d.x, d.y)) &&
    !buildings.has(cellKey(d.x, d.y)) &&
    !props.has(cellKey(d.x, d.y))
      ? [i]
      : [],
  )
}

// Everything a box holds: its objects, the buildings and props wholly inside it, the animals
// in it of the pens that aren't, the decor that shows, its crops, and its tilled floor.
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
  const buildings = within(map.buildings).filter((i) => {
    const b = map.buildings[i]
    return inBox(box, b.x + b.width - 1, b.y + b.height - 1)
  })
  return {
    objects: within(map.objects),
    buildings,
    animals: map.buildings.flatMap((b, pen) =>
      buildings.includes(pen)
        ? []
        : b.animals.flatMap((a, i) =>
            inBox(box, b.x + a.dx, b.y + a.dy) ? [animalKey(pen, i)] : [],
          ),
    ),
    props: map.props.flatMap((p, i) =>
      propCells(p, sizes).every((c) => inBox(box, c.x, c.y)) ? [i] : [],
    ),
    decor: shownDecor(map, sizes).filter((i) =>
      inBox(box, map.decor[i].x, map.decor[i].y),
    ),
    crops: within(map.crops),
    tilled,
  }
}

// The one thing a click on a cell picks: its object, or else its animal, or else the building
// or prop covering it, or else its decor, or else its tilled ground and crop together.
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
  if (animal) return { ...NONE, animals: [animal] }
  const building = buildingAt(map, x, y)
  if (building !== -1) return { ...NONE, buildings: [building] }
  const prop = propAt(map, x, y, sizes)
  if (prop !== -1) return { ...NONE, props: [prop] }
  const decor = decorAt(map, x, y, sizes)
  if (decor !== -1) return { ...NONE, decor: [decor] }
  const crop = map.crops.findIndex((c) => c.x === x && c.y === y)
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
    ...p.animals.map((key) => animalCell(map, key)),
    ...p.props.flatMap((i) => propCells(map.props[i], sizes)),
    ...p.decor.map((i) => map.decor[i]),
    ...p.crops.map((i) => map.crops[i]),
  ]
  return new Set([...cells.map((c) => cellKey(c.x, c.y)), ...p.tilled])
}

// The cells the pieces would land on moved by (dx, dy), and whether each is blocked: not
// floor, or with something not moving on it. An object, building, or prop can land on decor,
// which it hides, as when it moves alone; decor, crops, and tilled cells can't. An animal lands
// only in a pen's yard, of a pen that stays or moves along, with nothing else on its cell.
export function landing(
  given: GameMap,
  p: Pieces,
  dx: number,
  dy: number,
  sizes: PropSizes = {},
): (Cell & { blocked: boolean })[] {
  const map = full(given)
  const others = <T>(list: T[], picked: number[]) =>
    list.filter((_, i) => !picked.includes(i))
  const keys = (cells: Cell[]) => new Set(cells.map((c) => cellKey(c.x, c.y)))
  const taken = keys([
    ...others(map.objects, p.objects),
    ...others(map.props, p.props).flatMap((q) => propCells(q, sizes)),
    ...others(map.crops, p.crops),
  ])
  for (let y = 0; y < map.height; y++)
    for (let x = 0; x < map.width; x++)
      if (isTilled(map, x, y) && !p.tilled.includes(cellKey(x, y)))
        taken.add(cellKey(x, y))
  const blocked = new Set([
    ...taken,
    ...keys(others(map.buildings, p.buildings).flatMap(cellsOf)),
  ])
  const herd = loose(p)
  const pens = map.buildings.map((b, i) =>
    p.buildings.includes(i) ? { ...b, x: b.x + dx, y: b.y + dy } : b,
  )
  const standing = keys(
    pens.flatMap((b, pen) =>
      b.animals.flatMap((a, i) =>
        herd.includes(animalKey(pen, i))
          ? []
          : [{ x: b.x + a.dx, y: b.y + a.dy }],
      ),
    ),
  )
  const animals = herd.map((key) => {
    const from = animalCell(map, key)
    const x = from.x + dx
    const y = from.y + dy
    const at = cellKey(x, y)
    return {
      x,
      y,
      blocked:
        map.tiles[y]?.[x] !== 0 ||
        taken.has(at) ||
        standing.has(at) ||
        !pens.some((b) => inYard(b, x, y)),
    }
  })
  const covered = keys(others(map.decor, p.decor))
  const land = (cells: Cell[], onDecor: boolean) =>
    cells.map(({ x: fromX, y: fromY }) => {
      const x = fromX + dx
      const y = fromY + dy
      const key = cellKey(x, y)
      return {
        x,
        y,
        blocked:
          map.tiles[y]?.[x] !== 0 ||
          blocked.has(key) ||
          (!onDecor && covered.has(key)),
      }
    })
  return [
    ...land(
      [
        ...p.objects.map((i) => map.objects[i]),
        ...p.buildings.flatMap((i) => cellsOf(map.buildings[i])),
        ...p.props.flatMap((i) => propCells(map.props[i], sizes)),
      ],
      true,
    ),
    ...land(
      [
        ...p.decor.map((i) => map.decor[i]),
        ...p.crops.map((i) => map.crops[i]),
        ...p.tilled.map(parse),
      ],
      false,
    ),
    ...animals,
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
// blockedCell). Tilled cells leave grass behind, and an animal goes to the pen it lands in.
export function movePieces(
  given: GameMap,
  p: Pieces,
  dx: number,
  dy: number,
  sizes: PropSizes = {},
): GameMap {
  if (isEmpty(p) || (dx === 0 && dy === 0)) return given
  if (blockedCell(given, p, dx, dy, sizes)) return given
  const map = full(given)
  const tilled = p.tilled.map(parse)
  const shift = <T extends Cell>(list: T[], picked: number[]) =>
    list.map((item, i) =>
      picked.includes(i) ? { ...item, x: item.x + dx, y: item.y + dy } : item,
    )
  const herd = loose(p)
  const buildings = shift(map.buildings, p.buildings).map((b, pen) => ({
    ...b,
    animals: b.animals.filter((_, i) => !herd.includes(animalKey(pen, i))),
  }))
  for (const key of herd) {
    const [pen, i] = parseAnimal(key)
    const from = animalCell(map, key)
    const x = from.x + dx
    const y = from.y + dy
    const to = buildings.findIndex((b) => inYard(b, x, y))
    const b = buildings[to]
    const animal = {
      ...map.buildings[pen].animals[i],
      dx: x - b.x,
      dy: y - b.y,
    }
    buildings[to] = { ...b, animals: [...b.animals, animal] }
  }
  const next: GameMap = {
    ...map,
    objects: shift(map.objects, p.objects),
    buildings,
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

// Erases the pieces, as one edit. Tilled cells turn back to grass. A pen takes its animals.
export function erasePieces(given: GameMap, p: Pieces): GameMap {
  if (isEmpty(p)) return given
  const map = full(given)
  const keep = <T>(list: T[], picked: number[]) =>
    list.filter((_, i) => !picked.includes(i))
  const buildings = map.buildings.map((b, pen) => ({
    ...b,
    animals: b.animals.filter((_, i) => !p.animals.includes(animalKey(pen, i))),
  }))
  const next: GameMap = {
    ...map,
    objects: keep(map.objects, p.objects),
    buildings: keep(buildings, p.buildings),
    props: keep(map.props, p.props),
    decor: keep(map.decor, p.decor),
    crops: keep(map.crops, p.crops),
  }
  if (p.tilled.length === 0) return next
  const ground = map.ground!.map((row) => [...row])
  for (const { x, y } of p.tilled.map(parse)) ground[y][x] = 0
  return { ...next, ground }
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
  return { kind, x, y, width, height, door: Math.floor(width / 2), animals: [] }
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
// decor, decor can't. A building takes `size`, or its default. An animal goes in the pen whose
// yard it's placed in.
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
    case 'object': {
      // A pen's yard is open ground, where an object can go, as it can move there, but not
      // onto an animal.
      const pen = map.buildings.findIndex(
        (b) =>
          inYard(b, x, y) &&
          !b.animals.some((a) => b.x + a.dx === x && b.y + a.dy === y),
      )
      const objects = [...map.objects, { kind: p.kind as ObjectKind, x, y }]
      const piece = { ...NONE, objects: [map.objects.length] }
      const open =
        pen === -1
          ? map
          : { ...map, buildings: map.buildings.toSpliced(pen, 1) }
      return {
        next: { ...map, objects },
        cells: landing({ ...open, objects }, piece, 0, 0, sizes),
      }
    }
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
    case 'decor':
      return add(
        {
          ...map,
          decor: [...map.decor, { kind: p.kind as Decor['kind'], x, y }],
        },
        { ...NONE, decor: [map.decor.length] },
      )
    case 'animal': {
      const pen = map.buildings.findIndex((b) => inYard(b, x, y))
      if (pen === -1) return { next: given, cells: [{ x, y, blocked: true }] }
      const b = map.buildings[pen]
      const kind = p.kind as Building['animals'][number]['kind']
      const animals = [...b.animals, { kind, dx: x - b.x, dy: y - b.y }]
      return add(
        {
          ...map,
          buildings: map.buildings.toSpliced(pen, 1, { ...b, animals }),
        },
        { ...NONE, animals: [animalKey(pen, b.animals.length)] },
      )
    }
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
