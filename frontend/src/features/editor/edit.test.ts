import { expect, test } from 'vitest'
import type { GameMap } from '../../api/client'
import {
  buildingAt,
  eraseObject,
  eraseZone,
  inYard,
  line,
  moveBuilding,
  moveObject,
  moveZone,
  objectAt,
  paintGround,
  paintTile,
  placeObject,
  zoneOf,
} from './edit'

const map: GameMap = {
  width: 3,
  height: 3,
  boundary: 'wall',
  zones: [],
  buildings: [],
  crops: [],
  decor: [],
  tiles: [
    [1, 2, 1],
    [1, 0, 1],
    [1, 1, 1],
  ],
  objects: [{ kind: 'guard', x: 1, y: 1 }],
}

test('paints a tile without changing the old map', () => {
  const next = paintTile(map, 1, 0, 1)
  expect(next.tiles[0]).toEqual([1, 1, 1])
  expect(map.tiles[0]).toEqual([1, 2, 1])
  expect(paintTile(map, 1, 0, 2)).toBe(map)
})

test('places an object, replacing the one on the cell', () => {
  expect(placeObject(map, 1, 0, 'key').objects).toEqual([
    { kind: 'guard', x: 1, y: 1 },
    { kind: 'key', x: 1, y: 0 },
  ])
  expect(placeObject(map, 1, 1, 'chest').objects).toEqual([
    { kind: 'chest', x: 1, y: 1 },
  ])
  expect(placeObject(map, 1, 1, 'guard')).toBe(map)
})

test('erases the object on a cell', () => {
  expect(eraseObject(map, 1, 1).objects).toEqual([])
  expect(eraseObject(map, 0, 0)).toBe(map)
})

test('erases the decor on a cell once no object is on it', () => {
  const decor = [{ kind: 'tree' as const, x: 1, y: 1 }]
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

test('moves an object only to an empty cell', () => {
  const moved = moveObject(map, { x: 1, y: 1 }, 1, 0)
  expect(moved.objects).toEqual([{ kind: 'guard', x: 1, y: 0 }])
  expect(objectAt(moved, 1, 1)).toBe(-1)

  const two = placeObject(map, 1, 0, 'key')
  expect(moveObject(two, { x: 1, y: 1 }, 1, 0)).toBe(two)
  expect(moveObject(map, { x: 0, y: 0 }, 1, 0)).toBe(map)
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
  zones: [],
  tiles: Array.from({ length: 4 }, () => [0, 0, 0, 0, 0]),
  objects: [{ kind: 'key', x: 4, y: 0 }],
  buildings: [
    { kind: 'house', x: 1, y: 1, width: 2, height: 2, door: 1, animals: [] },
  ],
  crops: [],
  decor: [],
}

test('finds the building on every cell it covers', () => {
  expect(buildingAt(yard, 1, 1)).toBe(0)
  expect(buildingAt(yard, 2, 2)).toBe(0)
  expect(buildingAt(yard, 3, 2)).toBe(-1)
})

test('erasing any cell of a building erases all of it, but an object first', () => {
  expect(eraseObject(yard, 2, 2).buildings).toEqual([])
  const keyed = placeObject(yard, 1, 1, 'key')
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
    animals: [],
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
  zones: [{ kind: 'farm_plot', x: 1, y: 1, width: 2, height: 2 }],
  buildings: [],
  crops: [{ plant: 'wheat', stage: 2, x: 1, y: 1 }],
  decor: [{ kind: 'rocks', x: 3, y: 2 }],
}

test('paintGround lays ground, turning walls and void to floor but keeping doors', () => {
  const map = paintGround(plot, 5, 0, 1)
  expect(map.tiles[0]).toEqual([0, 0, 0, 0, 0, 0])
  expect(map.ground![0]).toEqual([0, 0, 0, 0, 0, 1])
  expect(paintGround(map, 5, 0, 1)).toBe(map)
  // A map without ground is grass everywhere.
  const bare = { ...plot, ground: null }
  expect(paintGround(bare, 0, 0, 0)).toBe(bare)
  expect(paintGround(bare, 0, 0, 1).ground![0]).toEqual([1, 0, 0, 0, 0, 0])
  const door = { ...plot, tiles: plot.tiles.with(0, [2, 0, 0, 0, 0, 1]) }
  expect(paintGround(door, 0, 0, 1).tiles[0][0]).toBe(2)
})

test('moveZone takes its crops, decor, and ground along, leaving grass', () => {
  const map = moveZone(plot, { x: 1, y: 1 }, 2, 1)
  expect(map.zones[0]).toMatchObject({ x: 2, y: 1 })
  expect(map.crops).toEqual([{ plant: 'wheat', stage: 2, x: 2, y: 1 }])
  expect(map.ground).toEqual([
    [0, 0, 0, 0, 0, 0],
    [0, 0, 2, 2, 0, 0],
    [0, 0, 1, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
  ])
  // The rocks it landed on are cleared.
  expect(map.decor).toEqual([])
})

test('moveZone does nothing off the map, onto a wall, an object, or another zone', () => {
  const at = { x: 1, y: 1 }
  expect(moveZone(plot, at, 0, 0)).not.toBe(plot)
  expect(moveZone(plot, at, 1, 3)).toBe(plot)
  expect(moveZone(plot, at, 4, 1)).toBe(plot)
  expect(moveZone(plot, at, 0, 2)).toBe(plot)
  const two = {
    ...plot,
    zones: [
      ...plot.zones,
      { kind: 'grove' as const, x: 3, y: 0, width: 2, height: 2 },
    ],
  }
  expect(moveZone(two, at, 2, 1)).toBe(two)
  expect(moveZone(plot, { x: 0, y: 0 }, 1, 0)).toBe(plot)
})

test('erase on a crop takes only the crop, and on a bare farm row the whole plot', () => {
  const map = eraseObject(plot, 1, 1)
  expect(map.crops).toEqual([])
  expect(map.zones).toEqual(plot.zones)
  expect(map.ground).toBe(plot.ground)
  expect(eraseObject(map, 1, 1).zones).toEqual([])
  // Grass in the plot is not the field.
  expect(eraseObject(plot, 2, 2)).toBe(plot)
})

test('zoneOf finds the zone whose main object is on a cell', () => {
  expect(zoneOf(plot, 1, 1)).toBe(0)
  expect(zoneOf(plot, 2, 1)).toBe(0)
  expect(zoneOf(plot, 2, 2)).toBe(-1)
  expect(zoneOf(plot, 4, 1)).toBe(-1)
  const lots: GameMap = {
    ...plot,
    ground: null,
    crops: [],
    zones: [
      { kind: 'house', x: 0, y: 0, width: 3, height: 3 },
      { kind: 'plaza', x: 3, y: 0, width: 2, height: 2 },
      { kind: 'grove', x: 3, y: 2, width: 2, height: 2 },
    ],
    buildings: [
      { kind: 'house', x: 0, y: 0, width: 3, height: 2, door: 1, animals: [] },
    ],
    decor: [
      { kind: 'notice_board', x: 3, y: 0 },
      { kind: 'sunflower', x: 4, y: 0 },
      { kind: 'tree', x: 3, y: 2 },
    ],
  }
  expect(zoneOf(lots, 1, 1)).toBe(0)
  expect(zoneOf(lots, 1, 2)).toBe(-1)
  expect(zoneOf(lots, 3, 0)).toBe(1)
  expect(zoneOf(lots, 4, 0)).toBe(-1)
  expect(zoneOf(lots, 3, 2)).toBe(-1)
  // Its main object takes the zone along when erased; other decor goes on its own.
  expect(eraseObject(lots, 2, 0).zones).toEqual(lots.zones.toSpliced(0, 1))
  expect(eraseObject(lots, 3, 0).zones).toEqual(lots.zones.toSpliced(1, 1))
  expect(eraseObject(lots, 4, 0).zones).toBe(lots.zones)
  expect(eraseObject(lots, 3, 2).zones).toBe(lots.zones)
  expect(eraseObject(lots, 4, 3)).toBe(lots)
})

test('eraseZone takes its crops and decor, and its farm rows back to grass', () => {
  const grove = { ...plot, decor: [{ kind: 'tree' as const, x: 2, y: 2 }] }
  const map = eraseZone(grove, 2, 2)
  expect(map.zones).toEqual([])
  expect(map.crops).toEqual([])
  expect(map.decor).toEqual([])
  expect(map.ground![1]).toEqual([0, 0, 0, 0, 0, 0])
  // Its dirt path stays.
  expect(map.ground![2][1]).toBe(1)
  expect(eraseZone(plot, 4, 3)).toBe(plot)
})

test('zones move and erase on maps saved before buildings and crops existed', () => {
  const { buildings: _b, crops: _c, ...old } = plot
  const saved = old as GameMap
  expect(moveZone(saved, { x: 1, y: 1 }, 2, 1).zones[0]).toMatchObject({ x: 2 })
  expect(eraseZone(saved, 1, 1).zones).toEqual([])
})
