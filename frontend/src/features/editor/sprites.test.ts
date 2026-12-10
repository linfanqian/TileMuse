import { expect, test } from 'vitest'
import type { Drawing } from '../../api/client'
import { sprites } from './sprites'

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
