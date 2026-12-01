import { expect, test } from 'vitest'
import type { GameMap } from '../../api/client'
import {
  buildingAt,
  eraseObject,
  inYard,
  line,
  moveBuilding,
  moveObject,
  objectAt,
  paintTile,
  placeObject,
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
