import { expect, test } from 'vitest'
import type { Drawing, GameMap } from '../../api/client'
import { projectDrawing, sprites } from './sprites'

const drawing: Drawing = {
  width: 2,
  height: 1,
  shift: 0,
  tile_size: 16,
  columns: 12,
  floor: [[48, 48]],
  decor: [[null, 268]],
  scenery: [[341, null]],
  walls: [[null, 25]],
  objects: [
    { kind: 'key', x: 0, y: 0, tile: 249 },
    { kind: 'statue', x: 1, y: 0, tile: null },
  ],
  tools: {},
  prop_sizes: {},
  placeables: [],
  zones: [],
}

test('finds each tile on the sheet and places it in floor, decor, scenery, walls, objects order', () => {
  expect(sprites(drawing)).toEqual([
    { sx: 0, sy: 64, dx: 0, dy: 0 }, // 48 = row 4, column 0
    { sx: 0, sy: 64, dx: 16, dy: 0 },
    { sx: 64, sy: 352, dx: 16, dy: 0 }, // 268 = row 22, column 4
    { sx: 80, sy: 448, dx: 0, dy: 0 }, // 341 = row 28, column 5
    { sx: 16, sy: 32, dx: 16, dy: 0 }, // 25 = row 2, column 1
    { sx: 144, sy: 320, dx: 0, dy: 0 }, // 249 = row 20, column 9
  ])
})

test('leaves out hidden layers, but never objects', () => {
  expect(
    sprites(drawing, { floor: true, decor: true, scenery: true, walls: true }),
  ).toEqual([{ sx: 144, sy: 320, dx: 0, dy: 0 }])
  expect(sprites(drawing, { walls: true })).toHaveLength(5)
})

const emptyMap: GameMap = {
  width: 4,
  height: 3,
  tiles: [
    [1, 1, 1, 1],
    [1, 0, 0, 1],
    [1, 1, 1, 1],
  ],
  boundary: 'wall',
  objects: [],
  buildings: [],
  animals: [],
  crops: [],
  props: [],
  decor: [],
  zones: [],
}

test('projectDrawing projects moved and placed object variants using placeables and shift', () => {
  const baseMap: GameMap = {
    ...emptyMap,
    objects: [{ kind: 'enemy', x: 1, y: 1, variant: 'cyclops' }],
  }
  const baseDrawing: Drawing = {
    ...drawing,
    width: 4,
    height: 4,
    shift: 1,
    floor: Array.from({ length: 4 }, () => Array(4).fill(48)),
    decor: Array.from({ length: 4 }, () => Array(4).fill(null)),
    scenery: Array.from({ length: 4 }, () => Array(4).fill(null)),
    walls: Array.from({ length: 4 }, () => Array(4).fill(null)),
    objects: [{ kind: 'enemy', x: 1, y: 2, tile: 109 }],
    placeables: [
      {
        kind: 'enemy',
        layer: 'object',
        tiles: [109],
        size: [1, 1],
        blocking: false,
        variant: 'cyclops',
      },
      {
        kind: 'npc',
        layer: 'object',
        tiles: [84],
        size: [1, 1],
        blocking: false,
        variant: 'wizard',
      },
    ],
  }
  const nextMap: GameMap = {
    ...baseMap,
    objects: [
      { kind: 'enemy', x: 2, y: 1, variant: 'cyclops' },
      { kind: 'npc', x: 1, y: 1, variant: 'wizard' },
    ],
  }

  const projected = projectDrawing(
    { map: baseMap, drawing: baseDrawing },
    nextMap,
  )
  expect(projected.map.objects).toBe(nextMap.objects)
  expect(projected.drawing.objects).toEqual([
    { kind: 'enemy', x: 2, y: 2, tile: 109 },
    { kind: 'npc', x: 1, y: 2, tile: 84 },
  ])
})

test('projectDrawing clears old prop scenery cells and stamps moved props', () => {
  const baseMap: GameMap = {
    ...emptyMap,
    props: [{ kind: 'barrel', x: 1, y: 1 }],
  }
  const scenery = Array.from({ length: 4 }, () =>
    Array<number | null>(4).fill(null),
  )
  scenery[2][1] = 82
  const baseDrawing: Drawing = {
    ...drawing,
    width: 4,
    height: 4,
    shift: 1,
    floor: Array.from({ length: 4 }, () => Array(4).fill(48)),
    decor: Array.from({ length: 4 }, () => Array(4).fill(null)),
    scenery,
    walls: Array.from({ length: 4 }, () => Array(4).fill(null)),
    objects: [],
    prop_sizes: { barrel: [1, 1] },
    placeables: [
      {
        kind: 'barrel',
        layer: 'prop',
        tiles: [82],
        size: [1, 1],
        blocking: true,
      },
    ],
  }
  const nextMap: GameMap = {
    ...baseMap,
    props: [{ kind: 'barrel', x: 2, y: 1 }],
  }

  const projected = projectDrawing(
    { map: baseMap, drawing: baseDrawing },
    nextMap,
  )
  expect(projected.map.props).toBe(nextMap.props)
  expect(projected.drawing.scenery[2][1]).toBeNull()
  expect(projected.drawing.scenery[2][2]).toBe(82)
})

test('projectDrawing hides decor covered by a moved object and restores uncovered decor', () => {
  const baseMap: GameMap = {
    ...emptyMap,
    objects: [{ kind: 'enemy', x: 1, y: 1, variant: 'cyclops' }],
    decor: [
      { kind: 'sunflower', x: 1, y: 1 },
      { kind: 'sunflower', x: 2, y: 1 },
    ],
  }
  const scenery = Array.from({ length: 4 }, () =>
    Array<number | null>(4).fill(null),
  )
  // (1,1) is covered by enemy so scenery is null; (2,1) shows flower tile 90.
  scenery[2][2] = 90
  const baseDrawing: Drawing = {
    ...drawing,
    width: 4,
    height: 4,
    shift: 1,
    floor: Array.from({ length: 4 }, () => Array(4).fill(48)),
    decor: Array.from({ length: 4 }, () => Array(4).fill(null)),
    scenery,
    walls: Array.from({ length: 4 }, () => Array(4).fill(null)),
    objects: [{ kind: 'enemy', x: 1, y: 2, tile: 109 }],
    placeables: [
      {
        kind: 'enemy',
        layer: 'object',
        tiles: [109],
        size: [1, 1],
        blocking: false,
        variant: 'cyclops',
      },
      {
        kind: 'sunflower',
        layer: 'decor',
        tiles: [90],
        size: [1, 1],
        blocking: false,
      },
    ],
  }
  const nextMap: GameMap = {
    ...baseMap,
    objects: [{ kind: 'enemy', x: 2, y: 1, variant: 'cyclops' }],
  }

  const projected = projectDrawing(
    { map: baseMap, drawing: baseDrawing },
    nextMap,
  )
  expect(projected.drawing.scenery[2][2]).toBeNull()
  expect(projected.drawing.scenery[2][1]).toBe(90)
})
