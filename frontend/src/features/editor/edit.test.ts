import { expect, test } from 'vitest'
import type { GameMap, Placeable, PropSizes, Tile } from '../../api/client'
import {
  animalAt,
  atEdge,
  doorFits,
  doorReachable,
  doorSide,
  blockedCell,
  boxOf,
  stretchBox,
  buildingAt,
  cellsOfPieces,
  decorAt,
  eraseObject,
  erasing,
  erasePieces,
  holds,
  landing,
  movePieces,
  NONE,
  pieceAt,
  piecesIn,
  union,
  without,
  inYard,
  line,
  moveBuilding,
  moveDecor,
  moveObject,
  objectAt,
  paintGround,
  paintTile,
  reshape,
  propAt,
  placePiece,
  placing,
  sizedBox,
  holdsZone,
  ungroup,
  zoneAt,
  zoneBox,
} from './edit'

const map: GameMap = {
  width: 3,
  height: 3,
  boundary: 'wall',
  buildings: [],
  animals: [],
  crops: [],
  decor: [],
  props: [],
  zones: [],
  tiles: [
    [1, 2, 1],
    [1, 0, 1],
    [1, 1, 1],
  ],
  objects: [{ kind: 'enemy', x: 1, y: 1 }],
}

test('paints a tile without changing the old map', () => {
  const next = paintTile(map, 1, 0, 1)
  expect(next.tiles[0]).toEqual([1, 1, 1])
  expect(map.tiles[0]).toEqual([1, 2, 1])
  expect(paintTile(map, 1, 0, 2)).toBe(map)
})

test('paints a door only where it leads out', () => {
  expect(atEdge(map, 0, 1)).toBe(true)
  // Inside the room, it would lead nowhere.
  expect(atEdge(map, 1, 1)).toBe(false)
  expect(paintTile(map, 1, 1, 2)).toBe(map)
  // Beside void is the edge too.
  const holed = paintTile(map, 1, 0, 3)
  expect(atEdge(holed, 1, 1)).toBe(true)
  // Unless the way out across the void runs into the map again.
  const bay: GameMap = {
    ...map,
    tiles: [
      [1, 1, 1],
      [1, 0, 1],
      [1, 3, 1],
      [1, 1, 1],
    ],
  }
  expect(doorSide(bay, 1, 1)).toBe(null)
  expect(paintTile(bay, 1, 1, 2)).toBe(bay)
  expect(doorSide(bay, 0, 2)).toBe('left')
  // Another side that leads out still takes it.
  const corner: GameMap = {
    ...bay,
    tiles: bay.tiles.map((row, y) => (y === 1 ? [3, 0, 1] : row)),
  }
  expect(doorSide(corner, 1, 1)).toBe('left')
})

test('paints a door only on a straight run of wall, away from corners', () => {
  const room: GameMap = {
    ...map,
    width: 7,
    height: 5,
    objects: [],
    tiles: [
      [1, 1, 1, 1, 1, 1, 1],
      ...Array.from({ length: 3 }, () => [1, 0, 0, 0, 0, 0, 1] as Tile[]),
      [1, 1, 1, 1, 1, 1, 1],
    ],
  }
  expect(paintTile(room, 3, 0, 2).tiles[0]).toEqual([1, 1, 1, 2, 1, 1, 1])
  expect(paintTile(room, 2, 0, 2).tiles[0][2]).toBe(2)
  expect(paintTile(room, 0, 2, 2).tiles[2][0]).toBe(2)
  // On a corner, or next to one, its frame would cover the corner.
  for (const [x, y] of [
    [0, 0],
    [1, 0],
    [0, 1],
    [6, 3],
    [5, 4],
  ]) {
    expect(atEdge(room, x, y)).toBe(true)
    expect(doorFits(room, x, y)).toBe(false)
    expect(paintTile(room, x, y, 2)).toBe(room)
  }
  // Nor next to another door, or two cells from one, where their ends would meet.
  const hall: GameMap = {
    ...room,
    width: 9,
    tiles: room.tiles.map((row) => [row[0], ...Array(7).fill(row[1]), row[6]]),
  }
  const doored = paintTile(hall, 3, 0, 2)
  expect(doored.tiles[0][3]).toBe(2)
  expect(paintTile(doored, 4, 0, 2)).toBe(doored)
  expect(paintTile(doored, 5, 0, 2)).toBe(doored)
  expect(paintTile(doored, 6, 0, 2).tiles[0][6]).toBe(2)
})

test('paints floor only inside the outline', () => {
  // On the edge, it would open the outline.
  expect(paintTile(map, 0, 1, 0)).toBe(map)
  expect(paintTile(map, 1, 0, 0)).toBe(map)
  const room: GameMap = {
    ...map,
    width: 5,
    height: 4,
    tiles: [
      [1, 1, 1, 1, 1],
      [1, 0, 1, 0, 1],
      [1, 0, 0, 0, 1],
      [1, 1, 1, 1, 1],
    ],
  }
  expect(paintTile(room, 2, 1, 0).tiles[1]).toEqual([1, 0, 0, 0, 1])
  expect(paintTile(room, 2, 0, 0)).toBe(room)
})

test('erase closes a door to wall once nothing else is on its cell', () => {
  const guarded = { ...map, objects: [{ kind: 'enemy' as const, x: 1, y: 0 }] }
  const once = eraseObject(guarded, 1, 0)
  expect(once.tiles[0]).toEqual([1, 2, 1])
  expect(eraseObject(once, 1, 0).tiles[0]).toEqual([1, 1, 1])
})

// A room in the middle of its rectangle, the outside around it, and a door on top.
const island: GameMap = {
  ...map,
  width: 7,
  height: 6,
  tiles: [
    [3, 3, 3, 3, 3, 3, 3],
    [3, 1, 1, 2, 1, 1, 3],
    [3, 1, 0, 0, 0, 1, 3],
    [3, 1, 0, 0, 0, 1, 3],
    [3, 1, 1, 1, 1, 1, 3],
    [3, 3, 3, 3, 3, 3, 3],
  ],
  objects: [],
}

const one = (x: number, y: number) => boxOf({ x, y }, { x, y })
// A wider room, with no door.
const wide: GameMap = {
  ...island,
  width: 9,
  tiles: [
    [3, 3, 3, 3, 3, 3, 3, 3, 3],
    [3, 1, 1, 1, 1, 1, 1, 1, 3],
    [3, 1, 0, 0, 0, 0, 0, 1, 3],
    [3, 1, 0, 0, 0, 0, 0, 1, 3],
    [3, 1, 1, 1, 1, 1, 1, 1, 3],
    [3, 3, 3, 3, 3, 3, 3, 3, 3],
  ],
}

test('Grow takes a box into the room, and the wall goes around it', () => {
  const { map: grown, blocked } = reshape(
    island,
    boxOf({ x: 5, y: 2 }, { x: 6, y: 3 }),
    'grow',
  )
  expect(blocked).toBe(null)
  // The ring has to fit in the map's rectangle, so the column on its edge stays outside.
  expect(grown.tiles).toEqual([
    [3, 3, 3, 3, 3, 3, 3],
    [3, 1, 1, 2, 1, 1, 1],
    [3, 1, 0, 0, 0, 0, 1],
    [3, 1, 0, 0, 0, 0, 1],
    [3, 1, 1, 1, 1, 1, 1],
    [3, 3, 3, 3, 3, 3, 3],
  ])
  // A wall no longer next to the outside joins the room.
  const step: GameMap = {
    ...island,
    tiles: [
      [3, 3, 3, 3, 3, 3, 3],
      [3, 3, 3, 1, 1, 1, 3],
      [3, 1, 1, 1, 0, 1, 3],
      [3, 1, 0, 0, 0, 1, 3],
      [3, 1, 1, 1, 1, 1, 3],
      [3, 3, 3, 3, 3, 3, 3],
    ],
  }
  expect(reshape(step, one(2, 2), 'grow').map.tiles.slice(1, 3)).toEqual([
    [3, 1, 1, 1, 1, 1, 3],
    [3, 1, 0, 0, 0, 1, 3],
  ])
  // Nothing to take in: on the map's edge, or away from the room.
  for (const [x, y] of [
    [6, 2],
    [0, 0],
    [3, 3],
  ])
    expect(reshape(island, one(x, y), 'grow')).toEqual({
      map: island,
      blocked: { why: 'spot', at: { x, y } },
    })
})

test('Shrink cuts a box out of the room, 3 cells wide on a straight edge', () => {
  const cut = boxOf({ x: 3, y: 2 }, { x: 5, y: 2 })
  const { map: shrunk, blocked } = reshape(wide, cut, 'shrink')
  expect(blocked).toBe(null)
  expect(shrunk.tiles.slice(1, 4)).toEqual([
    [3, 1, 1, 1, 3, 1, 1, 1, 3],
    [3, 1, 0, 1, 1, 1, 0, 1, 3],
    [3, 1, 0, 0, 0, 0, 0, 1, 3],
  ])
  // Grow puts it back.
  expect(reshape(shrunk, cut, 'grow').map.tiles).toEqual(wide.tiles)
  // Narrower, the wall would be two cells thick, so the cut widens along the edge to 3 cells,
  // around the box where it can.
  for (const box of [one(4, 2), boxOf({ x: 3, y: 2 }, { x: 4, y: 2 })])
    expect(reshape(wide, box, 'shrink').map.tiles).toEqual(shrunk.tiles)
  // A drag grows from the 3 cells the press widened to, rather than sliding them over.
  const from = { x: 4, y: 2 }
  expect(stretchBox(wide, from, { x: 5, y: 2 }, 'shrink')).toEqual(
    boxOf({ x: 3, y: 2 }, { x: 5, y: 2 }),
  )
  expect(stretchBox(wide, from, { x: 6, y: 2 }, 'shrink')).toEqual(
    boxOf({ x: 3, y: 2 }, { x: 6, y: 2 }),
  )
  // A press that couldn't widen doesn't carry the cut it tried into the drag.
  const guards = {
    ...wide,
    objects: [3, 5].map((x) => ({ kind: 'enemy', x, y: 2 })),
  }
  expect(stretchBox(guards, from, { x: 4, y: 3 }, 'shrink')).toEqual(
    boxOf(from, { x: 4, y: 3 }),
  )
  // Inside the room, a narrow cut doesn't widen into a hole.
  const edged = (x: number, y: number) =>
    x < 1 || y < 1 || x > 7 || y > 7
      ? 3
      : Math.min(x, y) === 1 || Math.max(x, y) === 7
        ? 1
        : 0
  const hall: GameMap = {
    ...wide,
    height: 9,
    tiles: Array.from({ length: 9 }, (_, y) =>
      Array.from({ length: 9 }, (_, x) => edged(x, y)),
    ),
    objects: [],
  }
  for (const box of [one(4, 4), boxOf({ x: 3, y: 4 }, { x: 5, y: 4 })])
    expect(reshape(hall, box, 'shrink').blocked?.why).toBe('narrow')
  // Where no 3 cells can go, what's in the way says so.
  const guarded = { ...wide, objects: [{ kind: 'enemy', x: 4, y: 2 }] }
  expect(reshape(guarded, one(4, 2), 'shrink').blocked).toEqual({
    why: 'piece',
    at: { x: 4, y: 2 },
  })
  // A corner goes a cell at a time.
  expect(reshape(wide, one(2, 2), 'shrink').map.tiles.slice(1, 3)).toEqual([
    [3, 3, 1, 1, 1, 1, 1, 1, 3],
    [3, 1, 1, 0, 0, 0, 0, 1, 3],
  ])
  expect(reshape(wide, one(1, 2), 'shrink').blocked?.why).toBe('spot')
})

test("Shrink doesn't cut the room in two, or away", () => {
  const across = boxOf({ x: 3, y: 2 }, { x: 5, y: 3 })
  expect(reshape(wide, across, 'shrink').blocked?.why).toBe('split')
  const all = boxOf({ x: 0, y: 0 }, { x: 8, y: 5 })
  expect(reshape(wide, all, 'shrink').blocked?.why).toBe('split')
})

test("Shrink doesn't take a cell with anything on it", () => {
  const cut = boxOf({ x: 3, y: 2 }, { x: 5, y: 2 })
  const pieces: [Partial<GameMap>, { x: number; y: number }][] = [
    [{ objects: [{ kind: 'enemy', x: 4, y: 2 }] }, { x: 4, y: 2 }],
    [{ animals: [{ kind: 'sheep', x: 4, y: 2 }] }, { x: 4, y: 2 }],
    [{ decor: [{ kind: 'rocks', x: 4, y: 2 }] }, { x: 4, y: 2 }],
    [{ crops: [{ plant: 'wheat', stage: 1, x: 4, y: 2 }] }, { x: 4, y: 2 }],
    [{ props: [{ kind: 'grave', x: 4, y: 2 }] }, { x: 4, y: 2 }],
    [
      { zones: [{ kind: 'grove', cells: [[4, 2]], reach: [] }] },
      { x: 4, y: 2 },
    ],
    [
      {
        buildings: [
          { kind: 'house', x: 3, y: 2, width: 3, height: 2, door: 1 },
        ],
      },
      { x: 3, y: 2 },
    ],
  ]
  for (const [piece, at] of pieces) {
    const held = { ...wide, ...piece }
    expect(reshape(held, cut, 'shrink', { grave: [1, 2] }).blocked).toEqual({
      why: 'piece',
      at,
    })
  }
})

test('a door with something on it, or leading nowhere, stays as it is', () => {
  const guarded = {
    ...island,
    objects: [{ kind: 'enemy', x: 3, y: 1 }],
  }
  const far = reshape(guarded, one(4, 3), 'shrink')
  expect(far.blocked).toBe(null)
  expect(far.map.tiles[1][3]).toBe(2)
  const stacked = {
    ...wide,
    tiles: wide.tiles
      .with(1, [3, 2, 1, 1, 1, 1, 1, 1, 3])
      .with(2, [3, 2, 0, 0, 0, 0, 0, 1, 3]),
  }
  const kept = reshape(stacked, one(6, 3), 'shrink')
  expect(kept.blocked).toBe(null)
  expect([kept.map.tiles[1][1], kept.map.tiles[2][1]]).toEqual([2, 2])
})

test("Grow doesn't close a door's way out, however far", () => {
  const far: GameMap = {
    ...map,
    width: 11,
    height: 7,
    tiles: [
      [3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3],
      [3, 3, 3, 3, 3, 3, 3, 1, 1, 1, 3],
      [3, 3, 3, 3, 3, 3, 3, 2, 0, 1, 3],
      [3, 1, 1, 1, 1, 1, 1, 1, 0, 1, 3],
      [3, 1, 0, 0, 0, 0, 0, 0, 0, 1, 3],
      [3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 3],
      [3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3],
    ],
    objects: [],
  }
  expect(reshape(far, one(2, 3), 'grow')).toEqual({
    map: far,
    blocked: { why: 'door', at: { x: 7, y: 2 } },
  })
})

test('a door follows its edge, or the map keeps its shape', () => {
  // Taken into the room, the door moves out to the new wall.
  const row = boxOf({ x: 1, y: 1 }, { x: 5, y: 1 })
  expect(reshape(island, row, 'grow').map.tiles.slice(0, 3)).toEqual([
    [1, 1, 1, 2, 1, 1, 1],
    [1, 0, 0, 0, 0, 0, 1],
    [1, 1, 0, 0, 0, 1, 1],
  ])
  // A door on a straight run of wall stays on one, so its ends never cover a corner.
  expect(reshape(island, one(3, 1), 'grow').blocked).toEqual({
    why: 'door',
    at: { x: 3, y: 1 },
  })
  const doored = {
    ...wide,
    tiles: wide.tiles.with(1, [3, 1, 1, 1, 2, 1, 1, 1, 3]),
  }
  const under = boxOf({ x: 3, y: 2 }, { x: 5, y: 2 })
  expect(reshape(doored, under, 'shrink').blocked?.why).toBe('door')
  const topRow = boxOf({ x: 2, y: 2 }, { x: 6, y: 2 })
  expect(reshape(doored, topRow, 'shrink').map.tiles[2]).toEqual([
    3, 1, 1, 1, 2, 1, 1, 1, 3,
  ])
  // A growth beside it that walls in its way out does nothing.
  expect(reshape(island, one(2, 1), 'grow')).toEqual({
    map: island,
    blocked: { why: 'door', at: { x: 3, y: 1 } },
  })
  // With the room inside it gone, it moves in to the new wall.
  const top = boxOf({ x: 2, y: 2 }, { x: 4, y: 2 })
  expect(reshape(island, top, 'shrink').map.tiles.slice(1, 4)).toEqual([
    [3, 3, 3, 3, 3, 3, 3],
    [3, 1, 1, 2, 1, 1, 3],
    [3, 1, 0, 0, 0, 1, 3],
  ])
  // Moved into another door's way in, the two would be one.
  const corner = {
    ...island,
    tiles: island.tiles
      .with(1, [3, 1, 2, 1, 1, 1, 3])
      .with(2, [3, 2, 0, 0, 0, 1, 3]),
  }
  expect(reshape(corner, one(2, 2), 'shrink').blocked).toEqual({
    why: 'door',
    at: { x: 1, y: 2 },
  })
})

test('erases the object on a cell', () => {
  expect(eraseObject(map, 1, 1).objects).toEqual([])
  expect(eraseObject(map, 0, 0)).toBe(map)
})

test('erases the decor on a cell once no object is on it', () => {
  const decor = [{ kind: 'pine' as const, x: 1, y: 1 }]
  const leafy = { ...map, decor, objects: [] }
  expect(eraseObject(leafy, 1, 1).decor).toEqual([])
  const covered = { ...leafy, objects: [{ kind: 'chest', x: 1, y: 1 }] }
  expect(eraseObject(covered, 1, 1)).toEqual({ ...covered, objects: [] })
  const saved = {
    ...map,
    objects: [],
    decor: undefined,
  } as unknown as typeof map
  expect(eraseObject(saved, 1, 1)).toBe(saved)
})

test('moves an object only to an empty floor cell', () => {
  const moved = moveObject(yard, { x: 4, y: 0 }, 3, 0)
  expect(moved.objects).toEqual([{ kind: 'key', x: 3, y: 0 }])
  expect(objectAt(moved, 4, 0)).toBe(-1)

  const two = {
    ...yard,
    objects: [...yard.objects, { kind: 'enemy', x: 3, y: 0 }],
  }
  expect(moveObject(two, { x: 4, y: 0 }, 3, 0)).toBe(two)
  expect(moveObject(map, { x: 1, y: 1 }, 1, 0)).toBe(map) // Door, not floor.
  expect(moveObject(yard, { x: 0, y: 0 }, 3, 0)).toBe(yard)
  const leafy = { ...yard, decor: [{ kind: 'pine' as const, x: 3, y: 0 }] }
  expect(moveObject(leafy, { x: 4, y: 0 }, 3, 0)).toBe(leafy)
})

test('the first object wins when a cell holds more than one', () => {
  const stacked = {
    ...map,
    objects: [...map.objects, { kind: 'key', x: 1, y: 1 }],
  }
  expect(objectAt(stacked, 1, 1)).toBe(0)
})

// A 5x4 floor with a 2x2 house at (1, 1), its door at (2, 2), and a key at (4, 0).
const yard: GameMap = {
  width: 5,
  height: 4,
  boundary: 'wall',
  tiles: Array.from({ length: 4 }, () => [0, 0, 0, 0, 0]),
  objects: [{ kind: 'key', x: 4, y: 0 }],
  buildings: [{ kind: 'house', x: 1, y: 1, width: 2, height: 2, door: 1 }],
  animals: [],
  crops: [],
  decor: [],
  props: [],
  zones: [],
}

test('finds the building on every cell it covers', () => {
  expect(buildingAt(yard, 1, 1)).toBe(0)
  expect(buildingAt(yard, 2, 2)).toBe(0)
  expect(buildingAt(yard, 3, 2)).toBe(-1)
})

test('erasing says what a click with Erase removes, and the cells it covers', () => {
  const covered = { ...yard, decor: [{ kind: 'pine' as const, x: 4, y: 0 }] }
  expect(erasing(covered, 4, 0)).toEqual({
    kind: 'key',
    cells: [{ kind: 'key', x: 4, y: 0 }],
  })
  expect(erasing(eraseObject(covered, 4, 0), 4, 0)?.kind).toBe('pine')
  expect(erasing(yard, 2, 2)).toEqual({
    kind: 'house',
    cells: [
      { x: 1, y: 1 },
      { x: 2, y: 1 },
      { x: 1, y: 2 },
      { x: 2, y: 2 },
    ],
  })
  expect(erasing(yard, 0, 3)).toBeNull()
  const doored = {
    ...yard,
    tiles: [
      [1, 2, 1],
      [1, 0, 1],
      [1, 1, 1],
    ] as GameMap['tiles'],
    width: 3,
    height: 3,
    objects: [],
    buildings: [],
  }
  expect(erasing(doored, 1, 0)).toEqual({
    kind: 'door',
    cells: [{ x: 1, y: 0 }],
  })
  expect(erasing(doored, 0, 0)).toBeNull()
})

test('erasing any cell of a building erases all of it, but an object first', () => {
  expect(eraseObject(yard, 2, 2).buildings).toEqual([])
  const keyed = {
    ...yard,
    objects: [...yard.objects, { kind: 'key', x: 1, y: 1 }],
  }
  expect(eraseObject(keyed, 1, 1).buildings).toEqual(yard.buildings)
})

test('moves a building whole, with the grabbed cell landing on the target', () => {
  const moved = moveBuilding(yard, { x: 2, y: 2 }, 3, 3)
  expect(moved.buildings).toEqual([{ ...yard.buildings[0], x: 2, y: 2 }])
  expect(moveBuilding(yard, { x: 1, y: 1 }, 4, 2)).toBe(yard) // Off the map.
  expect(moveBuilding(yard, { x: 1, y: 1 }, 3, 0)).toBe(yard) // Onto the key.
  const walled = paintTile(yard, 0, 3, 1)
  expect(moveBuilding(walled, { x: 1, y: 1 }, 0, 2)).toBe(walled) // Onto a wall.
  expect(moveBuilding(yard, { x: 1, y: 1 }, 1, 1)).toBe(yard)
  expect(moveBuilding(yard, { x: 0, y: 0 }, 1, 1)).toBe(yard)
})

test('a pen yard is the cells inside its fence, and a house has none', () => {
  const pen = {
    kind: 'pen' as const,
    x: 1,
    y: 1,
    width: 4,
    height: 3,
    door: 1,
  }
  expect(inYard(pen, 2, 2)).toBe(true)
  expect(inYard(pen, 3, 2)).toBe(true)
  expect(inYard(pen, 1, 2)).toBe(false)
  expect(inYard(pen, 2, 3)).toBe(false)
  expect(inYard({ ...pen, kind: 'house' }, 2, 2)).toBe(false)
})

test('line holds every cell between two cells, ends included', () => {
  expect(line({ x: 1, y: 1 }, { x: 4, y: 1 })).toEqual([
    { x: 1, y: 1 },
    { x: 2, y: 1 },
    { x: 3, y: 1 },
    { x: 4, y: 1 },
  ])
  expect(line({ x: 0, y: 0 }, { x: 2, y: 4 })).toHaveLength(5)
  expect(line({ x: 2, y: 2 }, { x: 2, y: 2 })).toEqual([{ x: 2, y: 2 }])
})

const plot: GameMap = {
  width: 6,
  height: 4,
  tiles: [
    [0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 1],
  ],
  ground: [
    [0, 0, 0, 0, 0, 0],
    [0, 2, 2, 0, 0, 0],
    [0, 1, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
  ],
  objects: [{ kind: 'player_spawn', x: 0, y: 3 }],
  boundary: 'forest',
  buildings: [],
  animals: [],
  crops: [{ plant: 'wheat', stage: 2, x: 1, y: 1 }],
  decor: [{ kind: 'rocks', x: 3, y: 2 }],
  props: [],
  zones: [],
}

test('paintGround lays ground, turning walls inside the outline to floor but keeping doors', () => {
  const walled = { ...plot, tiles: plot.tiles.with(1, [0, 0, 1, 0, 0, 1]) }
  const map = paintGround(walled, 2, 1, 1)
  expect(map.tiles[1]).toEqual([0, 0, 0, 0, 0, 1])
  expect(map.ground![1]).toEqual([0, 2, 1, 0, 0, 0])
  expect(paintGround(map, 2, 1, 1)).toBe(map)
  // The outline's walls stay.
  expect(paintGround(plot, 5, 0, 1)).toBe(plot)
  // A map without ground is grass everywhere.
  const bare = { ...plot, ground: null }
  expect(paintGround(bare, 0, 0, 0)).toBe(bare)
  expect(paintGround(bare, 0, 0, 1).ground![0]).toEqual([1, 0, 0, 0, 0, 0])
  const door = { ...plot, tiles: plot.tiles.with(0, [2, 0, 0, 0, 0, 1]) }
  expect(paintGround(door, 0, 0, 1).tiles[0][0]).toBe(2)
})

test('decorAt finds decor that shows, not decor under an object or building', () => {
  expect(decorAt(plot, 3, 2)).toBe(0)
  expect(decorAt(plot, 2, 2)).toBe(-1)
  const covered = { ...plot, objects: [{ kind: 'chest', x: 3, y: 2 }] }
  expect(decorAt(covered, 3, 2)).toBe(-1)
  const walled = paintTile(plot, 3, 2, 1)
  expect(walled.decor).toEqual([])
  expect(paintTile(walled, 3, 2, 0).decor).toEqual([])
  const buried = { ...plot, tiles: walled.tiles }
  expect(decorAt(buried, 3, 2)).toBe(-1)
  expect(moveDecor(buried, { x: 3, y: 2 }, 4, 0)).toBe(buried)
  const { decor: _d, ...old } = plot
  expect(decorAt(old as GameMap, 3, 2)).toBe(-1)
})

test('moveDecor moves one piece of decor to open floor', () => {
  const map = moveDecor(plot, { x: 3, y: 2 }, 4, 0)
  expect(map.decor).toEqual([{ kind: 'rocks', x: 4, y: 0 }])
  // Onto a dirt path is fine; the ground stays. Onto a crop or tilled ground is blocked.
  expect(moveDecor(plot, { x: 3, y: 2 }, 3, 1).ground).toBe(plot.ground)
  expect(moveDecor(plot, { x: 3, y: 2 }, 1, 1)).toBe(plot)
  // Ground brushes can still paint under decor.
  expect(paintGround(plot, 3, 2, 3).ground![2][3]).toBe(3)
})

test('moveDecor does nothing onto a wall, an object, a building, or other decor', () => {
  const at = { x: 3, y: 2 }
  expect(moveDecor(plot, at, 5, 0)).toBe(plot)
  expect(moveDecor(plot, at, 0, 3)).toBe(plot)
  expect(moveDecor(plot, at, 9, 9)).toBe(plot)
  const house = { kind: 'house' as const, x: 3, y: 0, width: 2, height: 1 }
  const built = { ...plot, buildings: [{ ...house, door: 0 }] }
  expect(moveDecor(built, at, 4, 0)).toBe(built)
  const tree = { kind: 'pine' as const, x: 4, y: 0 }
  const two = { ...plot, decor: [...plot.decor!, tree] }
  expect(moveDecor(two, at, 4, 0)).toBe(two)
  expect(moveDecor(plot, { x: 2, y: 2 }, 4, 0)).toBe(plot)
})

test('erase on a crop takes only the crop, and on a bare cell nothing', () => {
  const map = eraseObject(plot, 1, 1)
  expect(map.crops).toEqual([])
  expect(map.ground).toBe(plot.ground)
  expect(eraseObject(map, 1, 1)).toBe(map)
  expect(eraseObject(plot, 4, 3)).toBe(plot)
})

// A row of open grass: two tilled cells with a crop on the first, a flower, a chest, and a
// 2-by-1 house.
const row: GameMap = {
  width: 8,
  height: 3,
  boundary: 'wall',
  tiles: [
    [0, 0, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0, 0, 1],
  ],
  ground: [
    [2, 2, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0, 0, 0],
  ],
  objects: [{ kind: 'chest', x: 3, y: 0 }],
  animals: [],
  buildings: [{ kind: 'house', x: 4, y: 0, width: 2, height: 1, door: 0 }],
  crops: [{ plant: 'wheat', stage: 2, x: 0, y: 0 }],
  decor: [{ kind: 'sunflower', x: 2, y: 0 }],
  props: [],
  zones: [],
}
const all = piecesIn(row, boxOf({ x: 0, y: 0 }, { x: 5, y: 0 }))

test('a box holds everything movable in it, and buildings only whole', () => {
  expect(all).toEqual({
    objects: [0],
    buildings: [0],
    animals: [],
    props: [],
    decor: [0],
    crops: [0],
    tilled: ['0,0', '1,0'],
    zones: [],
  })
  const cut = piecesIn(row, boxOf({ x: 0, y: 0 }, { x: 4, y: 0 }))
  expect(cut.buildings).toEqual([])
  expect(cellsOfPieces(row, all)).toEqual(
    new Set(['3,0', '4,0', '5,0', '2,0', '0,0', '1,0']),
  )
})

test('a click picks one thing, a tilled cell with its crop', () => {
  expect(pieceAt(row, 0, 0)).toEqual({ ...NONE, crops: [0], tilled: ['0,0'] })
  expect(pieceAt(row, 5, 0)).toEqual({ ...NONE, buildings: [0] })
  expect(pieceAt(row, 6, 0)).toEqual(NONE)
  const both = union(pieceAt(row, 3, 0), pieceAt(row, 2, 0))
  expect(holds(both, pieceAt(row, 3, 0))).toBe(true)
  expect(without(both, pieceAt(row, 3, 0))).toEqual({ ...NONE, decor: [0] })
  expect(holds(both, NONE)).toBe(false)
})

test('moves everything in a selection together, leaving grass behind', () => {
  const moved = movePieces(row, all, 0, 1)
  expect(moved.objects).toEqual([{ kind: 'chest', x: 3, y: 1 }])
  expect(moved.buildings[0]).toMatchObject({ x: 4, y: 1 })
  expect(moved.decor).toEqual([{ kind: 'sunflower', x: 2, y: 1 }])
  expect(moved.crops[0]).toMatchObject({ x: 0, y: 1 })
  expect(moved.ground?.[0]).toEqual([0, 0, 0, 0, 0, 0, 0, 0])
  expect(moved.ground?.[1]).toEqual([2, 2, 0, 0, 0, 0, 0, 0])
  // Overlapping its old place.
  const tilled = piecesIn(row, boxOf({ x: 0, y: 0 }, { x: 1, y: 0 }))
  expect(movePieces(row, tilled, 1, 1).ground?.[1]).toEqual([
    0, 2, 2, 0, 0, 0, 0, 0,
  ])
  expect(movePieces(row, all, 0, 0)).toBe(row)
})

test('a selection moves only if every piece lands on free floor', () => {
  // The house would land on the wall.
  expect(movePieces(row, all, 2, 2)).toBe(row)
  // Off the map.
  expect(movePieces(row, all, 0, -1)).toBe(row)
  // The tilled cells onto the chest, which isn't selected.
  const tilled = piecesIn(row, boxOf({ x: 0, y: 0 }, { x: 1, y: 0 }))
  expect(movePieces(row, tilled, 2, 0)).toBe(row)
  // Neither a crop nor a chest can land on the flower, which isn't selected.
  expect(movePieces(row, pieceAt(row, 0, 0), 2, 0)).toBe(row)
  expect(movePieces(row, pieceAt(row, 3, 0), -1, 0)).toBe(row)
})

test('erases everything in a selection, and tilled cells turn to grass', () => {
  const erased = erasePieces(row, all)
  expect(erased).toMatchObject({
    objects: [],
    buildings: [],
    animals: [],
    decor: [],
    props: [],
    zones: [],
    crops: [],
  })
  expect(erased.ground?.[0]).toEqual([0, 0, 0, 0, 0, 0, 0, 0])
  expect(erasePieces(row, NONE)).toBe(row)
})

test('says where each piece would land, and which cells are blocked', () => {
  const chest = pieceAt(row, 3, 0)
  // The house isn't moving.
  expect(landing(row, chest, 1, 0)).toEqual([{ x: 4, y: 0, blocked: true }])
  expect(landing(row, chest, 0, 1)).toEqual([{ x: 3, y: 1, blocked: false }])
  expect(landing(row, pieceAt(row, 0, 0), 7, 2)).toEqual([
    { x: 7, y: 2, blocked: true },
    { x: 7, y: 2, blocked: true },
  ])
})

// Open floor with a 1x2 grave, a 3x1 table along the bottom, a chest, a flower, and a wall at
// the bottom right.
const SIZES: PropSizes = { grave: [1, 2], work_table: [3, 1] }
const hall: GameMap = {
  width: 6,
  height: 4,
  boundary: 'wall',
  tiles: [
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 1],
  ],
  objects: [{ kind: 'chest', x: 5, y: 0 }],
  buildings: [],
  animals: [],
  crops: [],
  decor: [{ kind: 'sunflower', x: 4, y: 2 }],
  props: [
    { kind: 'grave', x: 0, y: 0 },
    { kind: 'work_table', x: 1, y: 3 },
  ],
  zones: [],
}
const grave = { ...NONE, props: [0] }
const table = { ...NONE, props: [1] }

test('a click on any cell of a prop picks all of it', () => {
  expect(pieceAt(hall, 0, 1, SIZES)).toEqual(grave)
  expect(pieceAt(hall, 3, 3, SIZES)).toEqual(table)
  expect(cellsOfPieces(hall, grave, SIZES)).toEqual(new Set(['0,0', '0,1']))
  expect(cellsOfPieces(hall, table, SIZES)).toEqual(
    new Set(['1,3', '2,3', '3,3']),
  )
  // Without its kit's size, a prop covers only its top-left cell.
  expect(propAt(hall, 0, 1, {})).toBe(-1)
  expect(pieceAt(hall, 0, 0)).toEqual(grave)
})

test('a box holds a prop only whole', () => {
  const box = (x0: number, y0: number, x1: number, y1: number) =>
    piecesIn(hall, boxOf({ x: x0, y: y0 }, { x: x1, y: y1 }), SIZES).props
  expect(box(0, 0, 0, 1)).toEqual([0])
  expect(box(0, 0, 3, 0)).toEqual([])
  expect(box(1, 3, 3, 3)).toEqual([1])
  expect(box(1, 2, 2, 3)).toEqual([])
})

test('a prop moves whole, only if every cell lands on free floor', () => {
  expect(movePieces(hall, grave, 2, 0, SIZES).props[0]).toEqual({
    kind: 'grave',
    x: 2,
    y: 0,
  })
  expect(movePieces(hall, table, 0, -1, SIZES).props[1]).toEqual({
    kind: 'work_table',
    x: 1,
    y: 2,
  })
  // It cannot cover decor.
  expect(movePieces(hall, grave, 4, 1, SIZES)).toBe(hall)
  // Its last cell would land on the wall, or on the chest, or off the map.
  expect(movePieces(hall, table, 2, 0, SIZES)).toBe(hall)
  expect(blockedCell(hall, table, 2, 0, SIZES)).toEqual({ x: 5, y: 3 })
  expect(movePieces(hall, grave, 5, -1, SIZES)).toBe(hall)
  expect(movePieces(hall, table, 0, 1, SIZES)).toBe(hall)
  expect(landing(hall, table, 2, 0, SIZES)).toEqual([
    { x: 3, y: 3, blocked: false },
    { x: 4, y: 3, blocked: false },
    { x: 5, y: 3, blocked: true },
  ])
  // Nothing else lands on any of its cells.
  expect(moveObject(hall, { x: 5, y: 0 }, 0, 1, SIZES)).toBe(hall)
  expect(moveDecor(hall, { x: 4, y: 2 }, 3, 3, SIZES)).toBe(hall)
  expect(movePieces(hall, pieceAt(hall, 5, 0), -5, 1, SIZES)).toBe(hall)
})

test('erasing any cell of a prop erases all of it, and it hides decor under it', () => {
  expect(eraseObject(hall, 0, 1, SIZES).props).toEqual([hall.props[1]])
  expect(eraseObject(hall, 2, 3, SIZES).props).toEqual([hall.props[0]])
  expect(erasePieces(hall, table).props).toEqual([hall.props[0]])
  const covered = { ...hall, decor: [{ kind: 'weeds' as const, x: 0, y: 1 }] }
  expect(decorAt(covered, 0, 1, SIZES)).toBe(-1)
  expect(decorAt(covered, 0, 1)).toBe(0)
})

const shelf: Placeable = {
  kind: 'bookshelf',
  layer: 'prop',
  tiles: [7, 19],
  size: [1, 2],
  blocking: true,
  group: 'object',
}
const weeds: Placeable = {
  kind: 'weeds',
  layer: 'decor',
  tiles: [3],
  size: [1, 1],
  blocking: false,
  group: 'decor',
}

test('places a decoration on free floor, a prop whole', () => {
  expect(placePiece(hall, shelf, 2, 0, SIZES).props).toEqual([
    ...hall.props,
    { kind: 'bookshelf', x: 2, y: 0 },
  ])
  expect(placePiece(hall, weeds, 3, 1, SIZES).decor).toEqual([
    ...hall.decor,
    { kind: 'weeds', x: 3, y: 1 },
  ])
  // A prop cannot cover decor.
  expect(placePiece(hall, shelf, 4, 1, SIZES)).toBe(hall)
  // Its size comes with it, even where `sizes` doesn't list it.
  expect(placing(hall, shelf, 2, 0).cells).toEqual([
    { x: 2, y: 0, blocked: false },
    { x: 2, y: 1, blocked: false },
  ])
})

test("doesn't place a decoration where any cell it covers is taken or off the floor", () => {
  // The shelf's lower cell would land on the table, the wall, or off the map; on the chest.
  expect(placePiece(hall, shelf, 1, 2, SIZES)).toBe(hall)
  expect(placePiece(hall, shelf, 5, 2, SIZES)).toBe(hall)
  expect(placePiece(hall, shelf, 0, 3, SIZES)).toBe(hall)
  expect(placePiece(hall, shelf, 5, 0, SIZES)).toBe(hall)
  expect(placing(hall, shelf, 5, 2, SIZES).cells).toEqual([
    { x: 5, y: 2, blocked: false },
    { x: 5, y: 3, blocked: true },
  ])
  // Decor can't go on other decor, or under a prop.
  expect(placePiece(hall, weeds, 4, 2, SIZES)).toBe(hall)
  expect(placePiece(hall, weeds, 0, 1, SIZES)).toBe(hall)
})

const guard: Placeable = {
  kind: 'enemy',
  layer: 'object',
  tiles: [85],
  size: [1, 1],
  blocking: false,
}
const house: Placeable = {
  kind: 'house',
  layer: 'building',
  tiles: [],
  size: [3, 2],
  blocking: true,
  smallest: [3, 2],
  largest: [4, 3],
}

test('places an object or a building on free floor, a building at the size given', () => {
  expect(placePiece(hall, guard, 2, 1, SIZES).objects).toEqual([
    ...hall.objects,
    { kind: 'enemy', x: 2, y: 1 },
  ])
  // Not on the chest, the grave, or decor.
  expect(placePiece(hall, guard, 5, 0, SIZES)).toBe(hall)
  expect(placePiece(hall, guard, 0, 1, SIZES)).toBe(hall)
  expect(placePiece(hall, guard, 4, 2, SIZES)).toBe(hall)
  expect(placePiece(hall, house, 1, 0, SIZES).buildings).toEqual([
    { kind: 'house', x: 1, y: 0, width: 3, height: 2, door: 1 },
  ])
  // Three rows down from (1, 1) is the work table.
  expect(placePiece(hall, house, 1, 1, SIZES, [4, 3])).toBe(hall)
  expect(placePiece(hall, house, 1, 0, SIZES, [4, 2]).buildings[0]).toEqual({
    kind: 'house',
    x: 1,
    y: 0,
    width: 4,
    height: 2,
    door: 2,
  })
  // A building cannot cover decor or land off the map.
  expect(placePiece(hall, house, 2, 1, SIZES)).toBe(hall)
  expect(placePiece(hall, house, 4, 0, SIZES)).toBe(hall)
})

test("an object can go in a pen's yard, not on its fence", () => {
  const pen = { ...house, kind: 'pen', size: [3, 3] } satisfies Placeable
  const penned = placePiece(hall, pen, 1, 0, SIZES)
  expect(penned.buildings).toHaveLength(1)
  expect(placePiece(penned, guard, 2, 1, SIZES).objects).toContainEqual({
    kind: 'enemy',
    x: 2,
    y: 1,
  })
  expect(placePiece(penned, guard, 1, 1, SIZES)).toBe(penned)
  const flock = {
    ...penned,
    animals: [{ kind: 'sheep' as const, x: 2, y: 1 }],
  }
  expect(placePiece(flock, guard, 2, 1, SIZES)).toBe(flock)
})

const sheep: Placeable = { ...guard, kind: 'sheep', layer: 'animal' }
// Two pens side by side, each with a yard of 2 x 2, and a sheep in the first.
const farmyard: GameMap = {
  width: 9,
  height: 5,
  boundary: 'wall',
  tiles: Array.from({ length: 5 }, () => Array<0>(9).fill(0)),
  objects: [],
  buildings: [
    { kind: 'pen', x: 0, y: 0, width: 4, height: 4, door: 1 },
    { kind: 'pen', x: 5, y: 0, width: 4, height: 4, door: 1 },
  ],
  animals: [{ kind: 'sheep', x: 1, y: 1 }],
  decor: [],
  crops: [],
  props: [],
  zones: [],
}

// The map with each pen a zone, as one placed from the panel is, and what is wholly in its
// cells in it.
function zonedPens(map: GameMap): GameMap {
  const pens = map.buildings
  const zoneOf = (x: number, y: number) =>
    pens.findIndex(
      (b) => x >= b.x && x < b.x + b.width && y >= b.y && y < b.y + b.height,
    )
  const join = <T extends { x: number; y: number }>(list: T[] = []) =>
    list.map((t) =>
      zoneOf(t.x, t.y) === -1 ? t : { ...t, zone: zoneOf(t.x, t.y) },
    )
  return {
    ...map,
    zones: pens.map((b) => ({
      kind: b.kind,
      cells: Array.from(
        { length: b.width * b.height },
        (_, i): [number, number] => [
          b.x + (i % b.width),
          b.y + Math.floor(i / b.width),
        ],
      ),
      reach: [],
    })),
    buildings: pens.map((b, i) => ({ ...b, zone: i })),
    objects: join(map.objects),
    animals: join(map.animals),
    decor: join(map.decor),
    crops: join(map.crops),
  }
}

test('an animal places on any free floor cell, in a yard or not', () => {
  expect(placePiece(farmyard, sheep, 7, 2).animals).toEqual([
    { kind: 'sheep', x: 1, y: 1 },
    { kind: 'sheep', x: 7, y: 2 },
  ])
  expect(placePiece(farmyard, sheep, 4, 4).animals).toHaveLength(2)
  // Not on a fence, the sheep, an object, or decor.
  expect(placing(farmyard, sheep, 0, 1).cells).toEqual([
    { x: 0, y: 1, blocked: true },
  ])
  expect(placePiece(farmyard, sheep, 1, 1)).toBe(farmyard)
  const guarded = {
    ...farmyard,
    objects: [{ kind: 'enemy' as const, x: 2, y: 1 }],
  }
  expect(placePiece(guarded, sheep, 2, 1)).toBe(guarded)
  const rocky = { ...farmyard, decor: [{ kind: 'rocks' as const, x: 4, y: 4 }] }
  expect(placePiece(rocky, sheep, 4, 4)).toBe(rocky)
  // Decor in a yard shows, and keeps an animal off as anywhere, but a pen's zone carries both.
  const yardRocks = {
    ...rocky,
    decor: [{ kind: 'rocks' as const, x: 2, y: 2 }],
  }
  expect(placePiece(yardRocks, sheep, 2, 2)).toBe(yardRocks)
  // In a map saved with both on one cell, the animal hides the decor.
  const both = {
    ...yardRocks,
    animals: [{ kind: 'sheep' as const, x: 2, y: 2 }],
  }
  expect(decorAt(both, 2, 2)).toBe(-1)
  const under = zonedPens({
    ...rocky,
    animals: [],
    decor: [{ kind: 'rocks' as const, x: 1, y: 2 }],
  })
  expect(movePieces(under, { ...NONE, buildings: [0] }, 0, 1).decor).toEqual([
    { kind: 'rocks', x: 1, y: 3, zone: 0 },
  ])
})

test('a click on an animal picks it, not its pen, and it moves on its own', () => {
  const one = { ...NONE, animals: [0] }
  expect(animalAt(farmyard, 1, 1)).toBe(0)
  expect(pieceAt(farmyard, 1, 1)).toEqual(one)
  expect(pieceAt(farmyard, 2, 2)).toEqual({ ...NONE, buildings: [0] })
  expect(cellsOfPieces(farmyard, one)).toEqual(new Set(['1,1']))
  expect(movePieces(farmyard, one, 5, 1).animals).toEqual([
    { kind: 'sheep', x: 6, y: 2 },
  ])
  expect(movePieces(farmyard, one, 3, 3).animals).toEqual([
    { kind: 'sheep', x: 4, y: 4 },
  ])
  // Not onto a fence or another animal.
  expect(movePieces(farmyard, one, 0, -1)).toBe(farmyard)
  const two = placePiece(farmyard, sheep, 6, 1)
  expect(movePieces(two, one, 5, 0)).toBe(two)
})

test('an object and an animal move into a yard together, and an object or decor not onto an animal', () => {
  const loose = {
    ...farmyard,
    objects: [{ kind: 'enemy' as const, x: 4, y: 2 }],
    animals: [{ kind: 'sheep' as const, x: 4, y: 1 }],
  }
  const moved = movePieces(loose, { ...NONE, objects: [0], animals: [0] }, 2, 0)
  expect(moved.objects).toEqual([{ kind: 'enemy', x: 6, y: 2 }])
  expect(moved.animals).toEqual([{ kind: 'sheep', x: 6, y: 1 }])
  expect(moveObject(loose, { x: 4, y: 2 }, 4, 1)).toBe(loose)
  const rocky = { ...loose, decor: [{ kind: 'rocks' as const, x: 4, y: 3 }] }
  expect(moveDecor(rocky, { x: 4, y: 3 }, 4, 1)).toBe(rocky)
})

test("a pen's zone carries the animals in its yard, once if they are picked too", () => {
  const fenced = zonedPens(farmyard)
  const pen = { ...NONE, buildings: [0] }
  const carried = [{ kind: 'sheep', x: 1, y: 2, zone: 0 }]
  expect(movePieces(fenced, pen, 0, 1).animals).toEqual(carried)
  const both = { ...pen, animals: [0] }
  expect(movePieces(fenced, both, 0, 1).animals).toEqual(carried)
  // Moved alone too.
  expect(moveBuilding(fenced, { x: 2, y: 2 }, 2, 3).animals).toEqual(carried)
  // Not onto an animal outside it.
  const outside = placePiece(fenced, sheep, 4, 1)
  expect(movePieces(outside, pen, 1, 0)).toBe(outside)
  expect(moveBuilding(outside, { x: 2, y: 2 }, 3, 2)).toBe(outside)
  expect(piecesIn(fenced, boxOf({ x: 0, y: 0 }, { x: 3, y: 3 }))).toMatchObject(
    { buildings: [0], animals: [0], zones: [0] },
  )
  // A pen in no zone carries nothing, so it can't move onto the sheep in its yard.
  expect(movePieces(farmyard, pen, 0, 1)).toBe(farmyard)
})

test("a pen's zone carries everything in its yard, moved alone or with others", () => {
  const ground: NonNullable<GameMap['ground']> = farmyard.tiles.map((row) =>
    row.map(() => 0),
  )
  ground[2][2] = 2
  const stocked = zonedPens({
    ...farmyard,
    ground,
    objects: [{ kind: 'enemy', x: 2, y: 1 }],
    decor: [{ kind: 'rocks', x: 1, y: 2 }],
    crops: [{ plant: 'corn', stage: 1, x: 2, y: 2 }],
  })
  for (const moved of [
    moveBuilding(stocked, { x: 0, y: 0 }, 0, 1),
    movePieces(stocked, { ...NONE, buildings: [0] }, 0, 1),
  ]) {
    expect(moved.buildings?.[0]).toMatchObject({ x: 0, y: 1 })
    expect(moved.objects).toEqual([{ kind: 'enemy', x: 2, y: 2, zone: 0 }])
    expect(moved.animals).toEqual([{ kind: 'sheep', x: 1, y: 2, zone: 0 }])
    expect(moved.decor).toEqual([{ kind: 'rocks', x: 1, y: 3, zone: 0 }])
    expect(moved.crops).toEqual([
      { plant: 'corn', stage: 1, x: 2, y: 3, zone: 0 },
    ])
    expect(moved.ground?.[2][2]).toBe(0)
    expect(moved.ground?.[3][2]).toBe(2)
  }
})

test('a pen placed from the panel is a zone, and a sheep placed in its yard stays selectable on its own', () => {
  const pen = {
    ...house,
    kind: 'pen',
    size: [3, 3],
    zone: 'pen',
  } satisfies Placeable
  const placed = placePiece(
    { ...farmyard, buildings: [], animals: [] },
    pen,
    0,
    0,
  )
  expect(placed.zones).toEqual([
    {
      kind: 'pen',
      cells: Array.from({ length: 9 }, (_, i) => [i % 3, Math.floor(i / 3)]),
      reach: [],
    },
  ])
  expect(placed.buildings[0].zone).toBe(0)
  const withSheep = placePiece(placed, sheep, 1, 1)
  expect(withSheep.animals).toEqual([{ kind: 'sheep', x: 1, y: 1 }])
  expect(pieceAt(withSheep, 1, 1)).toEqual({ ...NONE, animals: [0] })
})

test('props and decor go in a yard, not on its fence, and are picked and erased before the pen', () => {
  const sizes = { bookshelf: [1, 2] as [number, number] }
  const shelved = placePiece(farmyard, shelf, 2, 1, sizes)
  expect(shelved.props).toEqual([{ kind: 'bookshelf', x: 2, y: 1 }])
  expect(pieceAt(shelved, 2, 2, sizes)).toEqual({ ...NONE, props: [0] })
  expect(eraseObject(shelved, 2, 2, sizes).buildings).toHaveLength(2)
  expect(eraseObject(shelved, 2, 2, sizes).props).toEqual([])
  const weedy = placePiece(farmyard, weeds, 1, 2)
  expect(weedy.decor).toEqual([{ kind: 'weeds', x: 1, y: 2 }])
  expect(pieceAt(weedy, 1, 2)).toEqual({ ...NONE, decor: [0] })
  expect(eraseObject(weedy, 1, 2).decor).toEqual([])
  expect(piecesIn(weedy, boxOf({ x: 1, y: 1 }, { x: 2, y: 2 }))).toMatchObject({
    decor: [0],
  })
  expect(moveDecor(weedy, { x: 1, y: 2 }, 2, 2).decor).toEqual([
    { kind: 'weeds', x: 2, y: 2 },
  ])
  expect(placePiece(farmyard, weeds, 0, 1)).toBe(farmyard)
  expect(placePiece(farmyard, shelf, 3, 1, sizes)).toBe(farmyard)
  expect(moveDecor(weedy, { x: 1, y: 2 }, 0, 2)).toBe(weedy)
  // A crop in a yard is picked and erased before the pen.
  const cropped = {
    ...farmyard,
    crops: [{ plant: 'corn' as const, stage: 1, x: 2, y: 2 }],
  }
  expect(pieceAt(cropped, 2, 2)).toEqual({ ...NONE, crops: [0] })
  expect(eraseObject(cropped, 2, 2).crops).toEqual([])
  expect(eraseObject(cropped, 2, 2).buildings).toHaveLength(2)
})

test("a new pen can't enclose what's already there", () => {
  const pen = {
    ...sheep,
    kind: 'pen',
    layer: 'building',
    size: [4, 4],
  } satisfies Placeable
  const open = { ...farmyard, buildings: [], animals: [] }
  const crop = { plant: 'corn' as const, stage: 1, x: 2, y: 2 }
  for (const map of [
    { ...open, crops: [crop] },
    { ...open, objects: [{ kind: 'enemy' as const, x: 2, y: 2 }] },
    { ...open, animals: [{ kind: 'sheep' as const, x: 2, y: 2 }] },
  ])
    expect(placePiece(map, pen, 1, 1)).toBe(map)
  expect(placePiece(open, pen, 1, 1).buildings).toHaveLength(1)
})

test('erasing an animal leaves its pen, and erasing the pen leaves its animals', () => {
  expect(erasePieces(farmyard, { ...NONE, animals: [0] }).animals).toEqual([])
  expect(eraseObject(farmyard, 1, 1).buildings).toHaveLength(2)
  expect(eraseObject(farmyard, 1, 1).animals).toEqual([])
  const erased = eraseObject(farmyard, 2, 2)
  expect(erased.buildings).toHaveLength(1)
  expect(erased.animals).toEqual(farmyard.animals)
})

test('a drag sizes a building to the box it spans, clamped to its limits', () => {
  expect(sizedBox(house, { x: 1, y: 1 }, { x: 1, y: 1 })).toEqual({
    x: 1,
    y: 1,
    size: [3, 2],
  })
  expect(sizedBox(house, { x: 1, y: 1 }, { x: 4, y: 3 })).toEqual({
    x: 1,
    y: 1,
    size: [4, 3],
  })
  // Up and left it grows from the cell the drag began on, at most as big as it can be.
  expect(sizedBox(house, { x: 6, y: 6 }, { x: 0, y: 0 })).toEqual({
    x: 3,
    y: 4,
    size: [4, 3],
  })
})

// A layout for the place panel: a map of a zone and what is in it, from its top-left cell.
function layout(
  kind: string,
  [width, height]: [number, number],
  cells: [number, number][],
  props: GameMap['props'] = [],
): GameMap {
  return {
    width,
    height,
    boundary: 'wall',
    tiles: Array.from({ length: height }, () => Array<0>(width).fill(0)),
    objects: [],
    buildings: [],
    animals: [],
    crops: [],
    decor: [],
    props: props.map((p) => ({ ...p, zone: 0 })),
    zones: [{ kind, cells, reach: [cells[0]] }],
  }
}
const zoned = (kind: string, map: GameMap): Placeable => ({
  kind,
  layer: 'zone',
  tiles: [],
  size: [map.width, map.height],
  blocking: true,
  layout: map,
})

// A shrine of a grave and, beside its foot, a table, over cells that aren't a box: an empty one
// right of the grave, and none above the table's far end.
const SHRINE_CELLS: [number, number][] = [
  [0, 0],
  [1, 0],
  [0, 1],
  [1, 1],
  [2, 1],
  [3, 1],
]
const shrine = zoned(
  'shrine',
  layout('shrine', [4, 2], SHRINE_CELLS, [
    { kind: 'grave', x: 0, y: 0 },
    { kind: 'work_table', x: 1, y: 1 },
  ]),
)
const at = (dx: number, dy: number, cells = SHRINE_CELLS) =>
  cells.map(([x, y]) => [x + dx, y + dy])
const room: GameMap = {
  ...hall,
  objects: [{ kind: 'chest', x: 5, y: 0 }],
  decor: [],
  props: [],
  zones: [],
}

test('places a zone as its things and its cells, a new zone each time, only where all of it fits', () => {
  const placed = placePiece(room, shrine, 0, 0, SIZES)
  expect(placed.props).toEqual([
    { kind: 'grave', x: 0, y: 0, zone: 0 },
    { kind: 'work_table', x: 1, y: 1, zone: 0 },
  ])
  expect(placed.zones).toEqual([
    { kind: 'shrine', cells: at(0, 0), reach: [[0, 0]] },
  ])
  const again = placePiece(placed, shrine, 1, 2, SIZES)
  expect(again.props.slice(2).map((p) => p.zone)).toEqual([1, 1])
  expect(again.zones[1].cells).toEqual(at(1, 2))
  // Its table would land on the wall, or its cells partly on the first shrine's.
  expect(placePiece(room, shrine, 2, 2, SIZES)).toBe(room)
  expect(placePiece(placed, shrine, 1, 0, SIZES)).toBe(placed)
  expect(placing(room, shrine, 2, 2, SIZES).cells).toContainEqual({
    x: 5,
    y: 3,
    blocked: true,
  })
  // Its empty cell can't cover anything already there.
  const chest = { ...room, objects: [{ kind: 'chest', x: 2, y: 0 }] }
  expect(placePiece(chest, shrine, 1, 0, SIZES)).toBe(chest)
})

test("a zone's things and cells are picked, boxed, moved, and erased together", () => {
  const map = placePiece(
    { ...room, props: [{ kind: 'grave', x: 5, y: 1 }] },
    shrine,
    0,
    0,
    SIZES,
  )
  const whole = { ...NONE, props: [1, 2], zones: [0] }
  expect(zoneAt(map, 1, 0)).toBe(0)
  expect(pieceAt(map, 2, 1, SIZES)).toEqual(whole)
  expect(pieceAt(map, 1, 0, SIZES)).toEqual(whole)
  expect(pieceAt(map, 5, 2, SIZES)).toEqual({ ...NONE, props: [0] })
  // A box holds a zone only with all of its cells.
  const box = (x1: number, y1: number) =>
    piecesIn(map, boxOf({ x: 0, y: 0 }, { x: x1, y: y1 }), SIZES)
  expect(box(3, 1)).toEqual(whole)
  expect(box(1, 1)).toEqual(NONE)
  const moved = movePieces(map, whole, 1, 2, SIZES)
  expect(moved.props.slice(1)).toEqual([
    { kind: 'grave', x: 1, y: 2, zone: 0 },
    { kind: 'work_table', x: 2, y: 3, zone: 0 },
  ])
  expect(moved.zones[0]).toEqual({
    kind: 'shrine',
    cells: at(1, 2),
    reach: [[1, 2]],
  })
  const erased = eraseObject(map, 1, 0, SIZES)
  expect(erased.props).toEqual([map.props[0]])
  expect(erased.zones).toEqual([])
  expect(erasing(map, 0, 1, SIZES)).toEqual({
    kind: 'shrine',
    cells: at(0, 0).map(([x, y]) => ({ x, y })),
  })
})

test('erasing a zone renumbers the zones after it', () => {
  const two = placePiece(
    placePiece(room, shrine, 0, 0, SIZES),
    shrine,
    1,
    2,
    SIZES,
  )
  const left = erasePieces(two, pieceAt(two, 0, 0, SIZES))
  expect(left.zones).toEqual([
    { kind: 'shrine', cells: at(1, 2), reach: [[1, 2]] },
  ])
  expect(left.props).toEqual([
    { kind: 'grave', x: 1, y: 2, zone: 0 },
    { kind: 'work_table', x: 2, y: 3, zone: 0 },
  ])
  expect(erasing(two, 2, 3, SIZES)?.cells).toHaveLength(6)
})

test('ungroup breaks a zone, and leaves each thing in it on its own', () => {
  const two = placePiece(
    placePiece(room, shrine, 0, 0, SIZES),
    shrine,
    1,
    2,
    SIZES,
  )
  const one = pieceAt(two, 0, 0, SIZES)
  expect(holdsZone(one)).toBe(true)
  const loose = ungroup(two, one)
  expect(loose.zones).toHaveLength(1)
  expect(loose.props.map((p) => p.zone)).toEqual([null, null, 0, 0])
  expect(pieceAt(loose, 0, 0, SIZES)).toEqual({ ...NONE, props: [0] })
  expect(pieceAt(loose, 1, 0, SIZES)).toEqual(NONE)
  expect(holdsZone({ ...NONE, props: [0] })).toBe(false)
  expect(ungroup(loose, { ...NONE, props: [0] })).toBe(loose)
})

// An empty court of 5×3 cells, to place a shrine in.
const court = zoned(
  'court',
  layout(
    'court',
    [5, 3],
    Array.from({ length: 15 }, (_, i) => [i % 5, Math.floor(i / 5)]),
  ),
)
const open: GameMap = { ...room, objects: [] }

test('a zone wholly in another nests there, moves with it, and stays itself', () => {
  const nested = placePiece(placePiece(open, court, 0, 0), shrine, 0, 0, SIZES)
  expect(nested.zones.map((z) => z.kind)).toEqual(['court', 'shrine'])
  expect(nested.props.map((p) => p.zone)).toEqual([1, 1])
  // A click on the shrine picks it; on the court, the court with the shrine in it.
  expect(pieceAt(nested, 2, 1, SIZES)).toEqual({
    ...NONE,
    props: [0, 1],
    zones: [1],
  })
  const all = pieceAt(nested, 4, 2, SIZES)
  expect(all).toEqual({ ...NONE, props: [0, 1], zones: [0, 1] })
  const moved = movePieces(nested, all, 1, 0, SIZES)
  expect(moved.zones[1].cells).toEqual(at(1, 0))
  expect(moved.props[0]).toEqual({ kind: 'grave', x: 1, y: 0, zone: 1 })
  // The shrine moves within the court, but not partly out of it.
  const shrineOnly = pieceAt(nested, 2, 1, SIZES)
  expect(movePieces(nested, shrineOnly, 1, 0, SIZES)).not.toBe(nested)
  expect(movePieces(nested, shrineOnly, 2, 0, SIZES)).toBe(nested)
  // Ungroup breaks the court; the shrine is still a zone.
  const broken = ungroup(nested, all)
  expect(broken.zones.map((z) => z.kind)).toEqual(['shrine'])
  expect(broken.props.map((p) => p.zone)).toEqual([0, 0])
})

test('a loose piece moved or placed into a zone stays loose and selectable on its own', () => {
  const map = placePiece(
    { ...open, props: [{ kind: 'grave', x: 5, y: 0 }] },
    court,
    0,
    0,
    SIZES,
  )
  const grave = { ...NONE, props: [0] }
  const movedGrave = movePieces(map, grave, -1, 0, SIZES)
  expect(movedGrave.props[0]).toEqual({ kind: 'grave', x: 4, y: 0 })
  expect(pieceAt(movedGrave, 4, 0, SIZES)).toEqual({ ...NONE, props: [0] })
  // Empty cells in the zone still pick the whole zone.
  expect(pieceAt(movedGrave, 2, 2, SIZES).zones).toEqual([0])

  const placed = placePiece(map, sheep, 2, 2)
  expect(placed.animals).toEqual([{ kind: 'sheep', x: 2, y: 2 }])
  expect(pieceAt(placed, 2, 2, SIZES)).toEqual({ ...NONE, animals: [0] })
  // Erasing the loose animal removes only the animal, leaving the zone intact.
  expect(erasing(placed, 2, 2, SIZES)).toMatchObject({
    kind: 'sheep',
    cells: [{ x: 2, y: 2 }],
  })
  const erased = eraseObject(placed, 2, 2, SIZES)
  expect(erased.animals).toEqual([])
  expect(erased.zones).toHaveLength(1)
})

test('an object or decor moved into a zone can be selected and moved right back out', () => {
  const map = placePiece(
    {
      ...open,
      objects: [{ kind: 'chest', x: 5, y: 0 }],
      decor: [{ kind: 'rocks', x: 5, y: 1 }],
    },
    court,
    0,
    0,
  )
  const chest = moveObject(map, { x: 5, y: 0 }, 1, 1)
  expect(chest.objects[0]).toEqual({ kind: 'chest', x: 1, y: 1 })
  expect(pieceAt(chest, 1, 1)).toEqual({ ...NONE, objects: [0] })
  const rocks = moveDecor(chest, { x: 5, y: 1 }, 2, 2)
  expect(rocks.decor[0]).toEqual({ kind: 'rocks', x: 2, y: 2 })
  expect(pieceAt(rocks, 2, 2)).toEqual({ ...NONE, decor: [0] })
  // Moving the loose chest back out leaves the zone where it is.
  const backOut = moveObject(rocks, { x: 1, y: 1 }, 5, 0)
  expect(backOut.objects[0]).toEqual({ kind: 'chest', x: 5, y: 0 })
  expect(backOut.zones).toEqual(rocks.zones)
})

test('a zone inside an ungrouped pen yard is picked and erased before the pen', () => {
  const yard: GameMap = {
    ...farmyard,
    animals: [],
    buildings: [{ kind: 'pen', x: 0, y: 0, width: 4, height: 4, door: 1 }],
    zones: [
      {
        kind: 'shrine',
        cells: [
          [1, 1],
          [2, 1],
        ],
        reach: [[1, 1]],
      },
    ],
  }
  expect(pieceAt(yard, 1, 1).zones).toEqual([0])
  expect(pieceAt(yard, 1, 1).buildings).toEqual([])
  const erased = eraseObject(yard, 1, 1)
  expect(erased.zones).toEqual([])
  expect(erased.buildings).toHaveLength(1)
  // Empty yard cell outside the nested zone still picks the pen.
  expect(pieceAt(yard, 2, 2)).toEqual({ ...NONE, buildings: [0] })
})

test("ground painted on a zone's cells moves and goes with it", () => {
  const grass = open.tiles.map((row) => row.map((): 0 => 0))
  const map = paintGround(
    placePiece({ ...open, ground: grass }, court, 0, 0),
    1,
    1,
    1,
  )
  const moved = movePieces(map, pieceAt(map, 4, 2), 1, 0)
  expect(moved.ground![1][1]).toBe(0)
  expect(moved.ground![1][2]).toBe(1)
  expect(erasePieces(map, pieceAt(map, 4, 2)).ground![1][1]).toBe(0)
})

test("a zone with tilled ground can't be placed on tilled ground already there", () => {
  const field = zoned('farm_plot', {
    ...layout(
      'farm_plot',
      [2, 1],
      [
        [0, 0],
        [1, 0],
      ],
    ),
    ground: [[2, 2]],
  })
  const grass = open.tiles.map((row) => row.map((): 0 | 2 => 0))
  const placed = placePiece({ ...open, ground: grass }, field, 0, 0)
  expect(placed.ground![0].slice(0, 2)).toEqual([2, 2])
  const tilled = { ...open, ground: grass.with(0, grass[0].with(1, 2)) }
  expect(placePiece(tilled, field, 0, 0)).toBe(tilled)
})

test('a zone lays its paving on its cells, which moves and erases with it', () => {
  const plaza = zoned('plaza', {
    ...layout(
      'plaza',
      [2, 1],
      [
        [0, 0],
        [1, 0],
      ],
    ),
    ground: [[3, 3]],
  })
  const grass = open.tiles.map((row) => row.map((): 0 | 3 => 0))
  const placed = placePiece({ ...open, ground: grass }, plaza, 1, 1)
  expect(placed.ground![1].slice(0, 4)).toEqual([0, 3, 3, 0])
  const moved = movePieces(placed, pieceAt(placed, 1, 1), 1, 0)
  expect(moved.ground![1].slice(0, 4)).toEqual([0, 0, 3, 3])
  expect(erasePieces(moved, pieceAt(moved, 2, 1)).ground![1]).toEqual(grass[1])
})

test("a paved zone can't be placed on tilled ground, and keeps its paving under a zone in it", () => {
  const paved = (w: number) =>
    zoned('plaza', {
      ...layout(
        'plaza',
        [w, 1],
        Array.from({ length: w }, (_, i): [number, number] => [i, 0]),
      ),
      ground: [Array<3>(w).fill(3)],
    })
  const grass = open.tiles.map((row) => row.map((): 0 | 2 | 3 => 0))
  const tilled = { ...open, ground: grass.with(1, grass[1].with(2, 2)) }
  expect(placePiece(tilled, paved(3), 1, 1)).toBe(tilled)
  const plaza = placePiece({ ...open, ground: grass }, paved(3), 1, 1)
  const inner = zoned('stall', layout('stall', [1, 1], [[0, 0]]))
  const nested = placePiece(plaza, inner, 2, 1)
  expect(nested.zones).toHaveLength(2)
  const moved = movePieces(nested, pieceAt(nested, 2, 1), 1, 0)
  expect(moved.zones![1].cells).toEqual([[3, 1]])
  expect(moved.ground![1].slice(0, 5)).toEqual([0, 3, 3, 3, 0])
  expect(
    erasePieces(moved, pieceAt(moved, 3, 1)).ground![1].slice(0, 5),
  ).toEqual([0, 3, 3, 3, 0])
})

test('a paved zone takes its paving with it from a zone holding another paved zone', () => {
  const row = (kind: string, w: number, ground: 0 | 3) =>
    zoned(kind, {
      ...layout(
        kind,
        [w, 1],
        Array.from({ length: w }, (_, i): [number, number] => [i, 0]),
      ),
      ground: [Array<0 | 3>(w).fill(ground)],
    })
  const grass = open.tiles.map((r) => r.map((): 0 | 3 => 0))
  const yard = placePiece({ ...open, ground: grass }, row('yard', 5, 0), 0, 1)
  const one = placePiece(yard, row('plaza', 1, 3), 0, 1)
  const both = placePiece(one, row('plaza', 1, 3), 4, 1)
  expect(both.zones).toHaveLength(3)
  const moved = movePieces(both, pieceAt(both, 0, 1), 2, 0)
  expect(moved.ground![1].slice(0, 5)).toEqual([0, 0, 3, 0, 3])
  expect(
    erasePieces(moved, pieceAt(moved, 2, 1)).ground![1].slice(0, 5),
  ).toEqual([0, 0, 0, 0, 3])
})

test("a pen's zone carries a zone all in its yard; no zone crosses a fence or house", () => {
  const sizes = { grave: [1, 2] as [number, number] }
  const box = (w: number): [number, number][] =>
    Array.from({ length: w * 2 }, (_, i) => [i % w, Math.floor(i / w)])
  const graves = zoned(
    'graves',
    layout('graves', [3, 2], box(3), [
      { kind: 'grave', x: 0, y: 0 },
      { kind: 'grave', x: 2, y: 0 },
    ]),
  )
  const pair = zoned(
    'graves',
    layout('graves', [2, 2], box(2), [
      { kind: 'grave', x: 0, y: 0 },
      { kind: 'grave', x: 1, y: 0 },
    ]),
  )
  const penYard = zonedPens({
    ...farmyard,
    height: 6,
    tiles: Array.from({ length: 6 }, () => Array<0>(9).fill(0)),
    buildings: [farmyard.buildings[0]],
    animals: [],
  })
  // All in the yard, it nests in the pen's zone and goes with it.
  const penned = placePiece(penYard, pair, 1, 1, sizes)
  const carried = movePieces(penned, { ...NONE, buildings: [0] }, 0, 1, sizes)
  expect(carried.props).toEqual([
    { kind: 'grave', x: 1, y: 2, zone: 1 },
    { kind: 'grave', x: 2, y: 2, zone: 1 },
  ])
  expect(carried.zones[1].cells).toEqual([
    [1, 2],
    [2, 2],
    [1, 3],
    [2, 3],
  ])
  // A zone with dirt painted on it moves about the yard, as tilled ground couldn't.
  const spot = zoned('spot', layout('spot', [1, 1], [[0, 0]]))
  const dirt = paintGround(placePiece(penYard, spot, 1, 1), 1, 1, 1)
  const along = movePieces(dirt, pieceAt(dirt, 1, 1), 1, 0)
  expect(along.zones[1].cells).toEqual([[2, 1]])
  expect(along.ground![1][2]).toBe(1)
  // Its cells would stand in the yard and on the fence at x = 3.
  expect(placePiece(penYard, graves, 2, 1, sizes)).toBe(penYard)
  expect(placing(penYard, graves, 2, 1, sizes).cells).toContainEqual({
    x: 3,
    y: 1,
    blocked: true,
  })
  const outside = placePiece(penYard, graves, 4, 1, sizes)
  expect(outside.props).toHaveLength(2)
  const whole = pieceAt(outside, 5, 1, sizes)
  // Moved left, its cells would cross the fence, and the pen moved right would cross them.
  expect(movePieces(outside, whole, -1, 0, sizes)).toBe(outside)
  expect(movePieces(outside, { ...NONE, buildings: [0] }, 1, 0, sizes)).toBe(
    outside,
  )
  // Clear of the pen, it moves.
  expect(movePieces(outside, whole, 1, 3, sizes).props).toEqual([
    { kind: 'grave', x: 5, y: 4, zone: 1 },
    { kind: 'grave', x: 7, y: 4, zone: 1 },
  ])
})

test("a rounded zone's sized box leaves out its corners, so a thing on one doesn't block it", () => {
  const grove = {
    ...zoned('grove', layout('grove', [3, 3], [[1, 1]])),
    shape: 'rounded',
  } satisfies Placeable
  const box = zoneBox(grove, [4, 3])
  expect(box.layout.zones[0].cells).toHaveLength(8)
  expect(box.layout.zones[0].cells).not.toContainEqual([3, 2])
  expect(
    zoneBox({ ...grove, shape: 'box' }, [4, 3]).layout.zones[0].cells,
  ).toHaveLength(12)
  // Too narrow to round, it keeps its corners.
  expect(zoneBox(grove, [4, 2]).layout.zones[0].cells).toHaveLength(8)
  const room = {
    ...layout('room', [6, 5], [[0, 0]]),
    zones: [],
    objects: [{ kind: 'chest', x: 4, y: 3 }],
  } as GameMap
  expect(placing(room, box, 1, 1).cells.some((c) => c.blocked)).toBe(false)
  expect(
    placing(room, zoneBox({ ...grove, shape: 'box' }, [4, 3]), 1, 1).cells,
  ).toContainEqual({ x: 4, y: 3, blocked: true })
})

test('placing and moving an object variant preserves its variant', () => {
  const cyclops: Placeable = {
    kind: 'enemy',
    layer: 'object',
    tiles: [109],
    size: [1, 1],
    blocking: false,
    variant: 'cyclops',
  }
  const placed = placePiece(yard, cyclops, 2, 0)
  expect(placed.objects).toContainEqual({
    kind: 'enemy',
    x: 2,
    y: 0,
    variant: 'cyclops',
  })
  const moved = moveObject(placed, { x: 2, y: 0 }, 3, 0)
  expect(moved.objects).toContainEqual({
    kind: 'enemy',
    x: 3,
    y: 0,
    variant: 'cyclops',
  })
})

test('doorFits requires a wall with floor inside and only guards two-row side-wall inner corners', () => {
  // L-shaped organic room: inner corner at (4, 3) (tiles above-right at (5, 2) are void).
  //  row 0: 1 1 1 1 1 3 3 3
  //  row 1: 1 0 0 0 1 3 3 3
  //  row 2: 1 0 0 0 1 3 3 3
  //  row 3: 1 0 0 0 1 1 1 1
  //  row 4: 1 0 0 0 0 0 0 1
  //  row 5: 1 0 0 0 0 0 0 1
  //  row 6: 1 1 1 1 1 1 1 1
  const lRoom: GameMap = {
    ...map,
    width: 8,
    height: 7,
    objects: [{ kind: 'player_spawn', x: 2, y: 4 }],
    tiles: [
      [1, 1, 1, 1, 1, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3],
      [1, 0, 0, 0, 1, 1, 1, 1],
      [1, 0, 0, 0, 0, 0, 0, 1],
      [1, 0, 0, 0, 0, 0, 0, 1],
      [1, 1, 1, 1, 1, 1, 1, 1],
    ],
  }
  // Top wall (6, 3) has wall neighbors (5, 3) and (7, 3) — (7, 3) is a corner so (6, 3) is not
  // straight. Shift right by 1 to make (6, 3) straight next to inner corner (4, 3):
  const wideL: GameMap = {
    ...lRoom,
    width: 9,
    tiles: [
      [1, 1, 1, 1, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 1, 1, 1, 1],
      [1, 0, 0, 0, 0, 0, 0, 0, 1],
      [1, 0, 0, 0, 0, 0, 0, 0, 1],
      [1, 1, 1, 1, 1, 1, 1, 1, 1],
    ],
  }
  // Top wall (6, 3) is two cells right of inner corner (4, 3) and has floor below at (6, 4):
  // valid on both two-row and single-row kits.
  expect(doorFits(wideL, 6, 3, true)).toBe(true)
  expect(doorFits(wideL, 6, 3, false)).toBe(true)

  // Right wall (4, 2) is adjacent to corner (4, 0) / inner corner (4, 3); add a taller wing so
  // (4, 2) has straight wall neighbors (4, 1) and (4, 3) with inner corner at (4, 4).
  const tallL: GameMap = {
    ...wideL,
    height: 8,
    tiles: [
      [1, 1, 1, 1, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 1, 1, 1, 1],
      [1, 0, 0, 0, 0, 0, 0, 0, 1],
      [1, 0, 0, 0, 0, 0, 0, 0, 1],
      [1, 1, 1, 1, 1, 1, 1, 1, 1],
    ],
  }
  // Side wall (4, 2) has bottom end (4, 3) right above inner corner (4, 4):
  // blocked on two-row kits (whose inner corner draws into (4, 3)), allowed on single-row kits.
  expect(doorFits(tallL, 4, 2, true)).toBe(false)
  expect(doorFits(tallL, 4, 2, false)).toBe(true)

  // Reshaping a single-row map keeps protecting that side door from losing its straight run.
  const sideDoored = paintTile(tallL, 4, 2, 2, false)
  expect(sideDoored.tiles[2][4]).toBe(2)
  expect(
    reshape(sideDoored, { x0: 1, y0: 1, x1: 3, y1: 1 }, 'shrink', {}, false)
      .blocked,
  ).toEqual({ why: 'door', at: { x: 4, y: 2 } })

  // Already a door -> not a valid wall for placing a door.
  const withDoor = paintTile(wideL, 6, 3, 2)
  expect(doorFits(withDoor, 6, 3)).toBe(false)

  // Wall with no floor directly inside (solid wall behind it) -> rejected.
  const thickWall: GameMap = {
    ...wideL,
    tiles: wideL.tiles.map((row, y) => (y === 4 ? row.with(6, 1) : row)),
  }
  expect(doorFits(thickWall, 6, 3)).toBe(false)
})

test('doorReachable matches backend walkability for blocking pieces and separated areas', () => {
  const room: GameMap = {
    ...map,
    width: 7,
    height: 5,
    objects: [{ kind: 'player_spawn', x: 1, y: 2 }],
    tiles: [
      [1, 1, 1, 1, 1, 1, 1],
      [1, 0, 0, 0, 0, 0, 1],
      [1, 0, 0, 0, 0, 0, 1],
      [1, 0, 0, 0, 0, 0, 1],
      [1, 1, 1, 1, 1, 1, 1],
    ],
  }
  const blocking = {
    objects: new Set(['chest']),
    props: new Set(['grave']),
    decor: new Set(['boulder']),
  }
  // Open path to top wall (3, 0).
  expect(doorReachable(room, 3, 0, {}, blocking)).toBe(true)

  // Chest directly inside (3, 1) blocks (3, 0).
  const chested: GameMap = {
    ...room,
    objects: [...room.objects, { kind: 'chest', x: 3, y: 1 }],
  }
  expect(doorReachable(chested, 3, 0, {}, blocking)).toBe(false)

  // Non-blocking enemy directly inside does not block (3, 0).
  const guarded: GameMap = {
    ...room,
    objects: [...room.objects, { kind: 'enemy', x: 3, y: 1 }],
  }
  expect(doorReachable(guarded, 3, 0, {}, blocking)).toBe(true)

  // Blocking prop directly inside blocks (3, 0).
  const propped: GameMap = {
    ...room,
    props: [{ kind: 'grave', x: 3, y: 1 }],
  }
  expect(doorReachable(propped, 3, 0, { grave: [1, 2] }, blocking)).toBe(false)

  // Blocking decor directly inside blocks (3, 0).
  const bouldered: GameMap = {
    ...room,
    decor: [{ kind: 'boulder', x: 3, y: 1 }],
  }
  expect(doorReachable(bouldered, 3, 0, {}, blocking)).toBe(false)

  // A vertical barrier of chests cuts off (5, 0) from player_spawn at (1, 2).
  const split: GameMap = {
    ...room,
    objects: [
      { kind: 'player_spawn', x: 1, y: 2 },
      { kind: 'chest', x: 3, y: 1 },
      { kind: 'chest', x: 3, y: 2 },
      { kind: 'chest', x: 3, y: 3 },
    ],
  }
  expect(doorReachable(split, 2, 0, {}, blocking)).toBe(true)
  expect(doorReachable(split, 4, 0, {}, blocking)).toBe(false)
})
