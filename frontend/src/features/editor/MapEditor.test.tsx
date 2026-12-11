import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import { Profiler, useState } from 'react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import * as client from '../../api/client'
import type { Drawing, GameMap, Placeable, Recipe } from '../../api/client'
import MapEditor, { NOTICE_MS } from './MapEditor'

vi.mock('../../api/client')

beforeEach(() => {
  vi.resetAllMocks()
  // Most tests read the colored cells drawn when the kit's tiles aren't there.
  vi.mocked(client.drawMap).mockRejectedValue(new Error('no drawing'))
})

const start: GameMap = {
  width: 4,
  height: 3,
  boundary: 'wall',
  buildings: [],
  animals: [],
  crops: [],
  decor: [],
  props: [],
  zones: [],
  tiles: [
    [1, 2, 1, 1],
    [1, 0, 0, 1],
    [1, 1, 1, 1],
  ],
  objects: [{ kind: 'player_spawn', x: 1, y: 1 }],
}

// Keeps the edited map, as App does, and records each change.
function setup(initial: GameMap = start) {
  const onChange = vi.fn()
  function Host() {
    const [map, setMap] = useState(initial)
    return (
      <MapEditor
        map={map}
        kit="dungeon"
        onChange={(next) => {
          onChange(next)
          setMap(next)
        }}
      />
    )
  }
  const { container } = render(<Host />)
  const cell = (x: number, y: number) =>
    screen.getAllByRole('gridcell')[y * initial.width + x]
  const tool = (name: string) =>
    fireEvent.click(screen.getByRole('button', { name }))
  return { onChange, cell, tool, container }
}

test('shows each object on its cell', () => {
  const { cell } = setup()
  expect(cell(1, 1).getAttribute('aria-label')).toBe(
    '(1, 1) · floor · player spawn',
  )
  expect(cell(1, 1).textContent).toBe('P')
})

test('the palette has select, erase, Undo, Redo, ungroup, Grow, Shrink, and door', () => {
  setup()
  const names = within(screen.getByRole('toolbar'))
    .getAllByRole('button')
    .map((b) => b.getAttribute('aria-label'))
  expect(names).toEqual([
    'select',
    'erase',
    'Undo',
    'Redo',
    'ungroup',
    'grow',
    'shrink',
    'door',
  ])
})

test('Undo next to erase undoes when it can, and keeps the tool', () => {
  const onUndo = vi.fn()
  const show = (canUndo: boolean) => (
    <MapEditor
      map={start}
      kit="dungeon"
      onChange={() => {}}
      onUndo={onUndo}
      canUndo={canUndo}
    />
  )
  const { rerender } = render(show(false))
  const undo = screen.getByRole('button', { name: 'Undo' })
  expect(undo.title).toBe('Undo (Ctrl+Z)')
  expect(undo.querySelector('svg')).not.toBeNull()
  expect(undo).toHaveProperty('disabled', true)

  rerender(show(true))
  fireEvent.click(screen.getByRole('button', { name: 'door' }))
  fireEvent.click(undo)
  expect(onUndo).toHaveBeenCalledTimes(1)
  expect(
    screen.getByRole('button', { name: 'door' }).getAttribute('aria-pressed'),
  ).toBe('true')
})

test('Redo next to Undo redoes when it can, and keeps the tool', () => {
  const onRedo = vi.fn()
  const show = (canRedo: boolean) => (
    <MapEditor
      map={start}
      kit="dungeon"
      onChange={() => {}}
      onRedo={onRedo}
      canRedo={canRedo}
    />
  )
  const { rerender } = render(show(false))
  const redo = screen.getByRole('button', { name: 'Redo' })
  expect(redo.title).toBe('Redo (Ctrl+Shift+Z)')
  expect(redo.querySelector('svg')).not.toBeNull()
  expect(redo).toHaveProperty('disabled', true)

  rerender(show(true))
  fireEvent.click(screen.getByRole('button', { name: 'door' }))
  fireEvent.click(redo)
  expect(onRedo).toHaveBeenCalledTimes(1)
  expect(
    screen.getByRole('button', { name: 'door' }).getAttribute('aria-pressed'),
  ).toBe('true')
})

test('select and erase show icons, not text', () => {
  setup()
  for (const name of ['select', 'erase']) {
    const button = screen.getByRole('button', { name })
    expect(button.querySelector('svg')).not.toBeNull()
    expect(button.textContent).toBe('')
  }
})

test('paints tiles and skips edits that change nothing', () => {
  const { onChange, cell, tool } = setup(doorless)
  tool('door')
  fireEvent.click(cell(3, 0))
  expect(onChange).toHaveBeenLastCalledWith(
    expect.objectContaining({
      tiles: [[1, 1, 1, 2, 1, 1], ...wide.tiles.slice(1)],
    }),
  )
  fireEvent.click(cell(3, 0))
  expect(onChange).toHaveBeenCalledTimes(1)
})

// A mouse move with the button down.
const held = { buttons: 1 }

// A room in the middle of its rectangle, with the outside around it and a door on top.
const island: GameMap = {
  ...start,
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
  objects: [{ kind: 'player_spawn', x: 3, y: 3 }],
}

test('Grow and Shrink move the room, its walls, and its door', () => {
  const { onChange, cell, tool } = setup(island)
  tool('shrink')
  fireEvent.mouseEnter(cell(4, 3))
  expect(screen.getByRole('status').textContent).toContain(
    '(4, 3) · floor · shrink',
  )
  fireEvent.click(cell(4, 3))
  expect(onChange.mock.lastCall?.[0].tiles.slice(3, 5)).toEqual([
    [3, 1, 0, 0, 1, 1, 3],
    [3, 1, 1, 1, 1, 3, 3],
  ])
  // A drag grows the box it spans, so the edge moves out.
  tool('grow')
  fireEvent.mouseDown(cell(5, 2))
  fireEvent.mouseEnter(cell(5, 3), held)
  fireEvent.mouseUp(window)
  expect(onChange).toHaveBeenCalledTimes(2)
  expect(onChange.mock.lastCall?.[0].tiles.slice(1, 5)).toEqual([
    [3, 1, 1, 2, 1, 1, 1],
    [3, 1, 0, 0, 0, 0, 1],
    [3, 1, 0, 0, 0, 0, 1],
    [3, 1, 1, 1, 1, 1, 1],
  ])
})

test('hovering Grow or Shrink outlines the cells it would change, or says why not', () => {
  const { cell, tool, container } = setup(island)
  const ghosts = (look = '') => container.querySelectorAll(`.drag-ghost${look}`)
  const status = () => screen.getByRole('status').textContent
  tool('shrink')
  fireEvent.mouseEnter(cell(4, 3))
  // The floor walled in, and the wall with no floor left by it.
  expect([ghosts().length, ghosts('.out').length]).toEqual([2, 2])
  // On a straight edge, one cell widens to 3 along it.
  fireEvent.mouseEnter(cell(3, 3))
  expect([ghosts().length, ghosts('.blocked').length]).toEqual([1, 1])
  expect(status()).toContain(
    '(3, 3) · floor · player spawn · shrink · in the way',
  )
  fireEvent.mouseEnter(cell(3, 2))
  expect(ghosts('.blocked')).toHaveLength(0)
  expect(ghosts('.out').length).toBeGreaterThanOrEqual(3)
  // What's in the way is outlined too.
  fireEvent.mouseEnter(cell(4, 2))
  expect(ghosts('.blocked')).toHaveLength(2)
  expect(status()).toContain("the door at (3, 1) can't move with the edge")
  tool('grow')
  fireEvent.mouseEnter(cell(5, 2))
  // The wall goes out with the room, so all it changes is gained.
  expect(ghosts().length).toBeGreaterThan(1)
  expect(ghosts('.out')).toHaveLength(0)
  expect(ghosts('.blocked')).toHaveLength(0)
})

test('a Grow or Shrink drag goes over a box, and drags back', () => {
  const { onChange, cell, tool } = setup(island)
  const alert = () => screen.queryByRole('alert')?.textContent
  tool('shrink')
  fireEvent.mouseDown(cell(2, 2))
  fireEvent.mouseEnter(cell(4, 2), held)
  fireEvent.mouseEnter(cell(4, 3), held)
  expect(alert()).toBe(
    "Can't shrink there: the room would be cut in two, or gone.",
  )
  fireEvent.mouseEnter(cell(4, 2), held)
  expect(alert()).toBe(undefined)
  fireEvent.mouseUp(window)
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(onChange.mock.lastCall?.[0].tiles.slice(1, 4)).toEqual([
    [3, 3, 3, 3, 3, 3, 3],
    [3, 1, 1, 2, 1, 1, 3],
    [3, 1, 0, 0, 0, 1, 3],
  ])
})

test('a right click with any tool but select picks select, and edits nothing', () => {
  const { onChange, cell, tool } = setup(island)
  const pressed = (name: string) =>
    screen.getByRole('button', { name }).getAttribute('aria-pressed')
  tool('door')
  fireEvent.mouseDown(cell(3, 0), { button: 2 })
  expect(fireEvent.contextMenu(cell(3, 0))).toBe(false)
  expect(pressed('select')).toBe('true')
  // With select on, the browser's menu opens as before.
  expect(fireEvent.contextMenu(cell(3, 0))).toBe(true)
  // A menu coming with no press first, as a Control-click on a Mac, picks select too,
  // and leaves the next right-click menu in select untouched.
  tool('grow')
  expect(fireEvent.contextMenu(cell(3, 3), { ctrlKey: true })).toBe(false)
  expect(pressed('select')).toBe('true')
  expect(fireEvent.contextMenu(cell(3, 0))).toBe(true)
  // Right-clicking the frame above the grid (an upper wall row) cancels too.
  tool('door')
  const frame = screen.getByRole('grid').parentElement!
  fireEvent.mouseDown(frame, { button: 2 })
  expect(fireEvent.contextMenu(frame)).toBe(false)
  expect(pressed('select')).toBe('true')
  expect(onChange).not.toHaveBeenCalled()
})

test('a right click mid-drag drops it, as Esc does, then picks select', () => {
  const { onChange, cell, tool } = setup(island)
  tool('shrink')
  fireEvent.mouseDown(cell(2, 2))
  fireEvent.mouseEnter(cell(4, 2), held)
  fireEvent.mouseDown(cell(4, 2), { button: 2, buttons: 3 })
  fireEvent.mouseUp(window, { button: 2 })
  expect(fireEvent.contextMenu(cell(4, 2))).toBe(false)
  fireEvent.mouseUp(window)
  fireEvent.click(cell(4, 2))
  expect(onChange).not.toHaveBeenCalled()
  expect(
    screen.getByRole('button', { name: 'select' }).getAttribute('aria-pressed'),
  ).toBe('true')
})

test("Grow and Shrink say why they can't", () => {
  const { onChange, cell, tool } = setup(island)
  const alert = () => screen.getByRole('alert').textContent
  tool('grow')
  fireEvent.click(cell(1, 1))
  expect(alert()).toBe(
    "Can't grow there: Grow takes in cells next to the room, inside the map's rectangle.",
  )
  fireEvent.click(cell(2, 1))
  expect(alert()).toBe(
    "Can't grow there: the door at (3, 1) can't move with the edge.",
  )
  tool('shrink')
  fireEvent.click(cell(1, 2))
  expect(alert()).toBe(
    "Can't shrink there: Shrink takes floor out of the room.",
  )
  fireEvent.mouseDown(cell(2, 3))
  fireEvent.mouseEnter(cell(4, 3), held)
  fireEvent.mouseUp(window)
  expect(alert()).toBe(
    "Can't shrink there: (3, 3) · floor · player spawn is in the way.",
  )
  expect(onChange).not.toHaveBeenCalled()
})

test('erase closes a door to wall', () => {
  const { onChange, cell, tool } = setup()
  tool('erase')
  fireEvent.click(cell(1, 0))
  expect(onChange.mock.lastCall?.[0].tiles[0]).toEqual([1, 1, 1, 1])
})

const wide: GameMap = {
  ...start,
  width: 6,
  height: 4,
  tiles: [
    [1, 2, 1, 1, 1, 1],
    [1, 0, 0, 0, 0, 1],
    [1, 0, 0, 0, 0, 1],
    [1, 1, 1, 1, 1, 1],
  ],
}
// `wide` without its door, so its top wall has room for one.
const doorless: GameMap = {
  ...wide,
  tiles: wide.tiles.with(0, [1, 1, 1, 1, 1, 1]),
}
// `wide` with a key on each cell of its first row, for Erase to drag over.
const keyed: GameMap = {
  ...wide,
  objects: [1, 2, 3, 4].map((x) => ({ kind: 'key' as const, x, y: 1 })),
}
const keysAt = (map: GameMap) => map.objects.map((o) => o.x)

test('a drag paints every cell it crosses as one edit', () => {
  const { onChange, cell, tool } = setup(keyed)
  tool('erase')
  fireEvent.mouseDown(cell(1, 1))
  fireEvent.mouseEnter(cell(2, 1), held)
  // A fast drag skips cells; they are erased too.
  fireEvent.mouseEnter(cell(4, 1), held)
  expect(onChange).not.toHaveBeenCalled()
  expect(cell(3, 1).getAttribute('aria-label')).toBe('(3, 1) · floor')
  fireEvent.mouseUp(window)
  fireEvent.click(cell(4, 1))
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(keysAt(onChange.mock.lastCall?.[0])).toEqual([])
})

test('a drag that leaves the map and comes back skips the cells it went around', () => {
  const { onChange, cell, tool } = setup(keyed)
  tool('erase')
  fireEvent.mouseDown(cell(1, 1))
  fireEvent.mouseLeave(screen.getByRole('grid'))
  fireEvent.mouseEnter(cell(4, 1), held)
  fireEvent.mouseUp(window)
  expect(keysAt(onChange.mock.lastCall?.[0])).toEqual([2, 3])
})

test('a drag is dropped if the map changes under it', () => {
  const onChange = vi.fn()
  const { rerender } = render(
    <MapEditor map={keyed} kit="dungeon" onChange={onChange} />,
  )
  const cell = (x: number, y: number) =>
    screen.getAllByRole('gridcell')[y * keyed.width + x]
  fireEvent.click(screen.getByRole('button', { name: 'erase' }))
  fireEvent.mouseDown(cell(1, 1))
  // As when App undoes the edit before this drag.
  const undone = { ...keyed, objects: [...keyed.objects] }
  rerender(<MapEditor map={undone} kit="dungeon" onChange={onChange} />)
  expect(cell(1, 1).getAttribute('aria-label')).toBe('(1, 1) · floor · key')
  fireEvent.mouseEnter(cell(2, 1), held)
  fireEvent.mouseUp(window)
  expect(onChange).not.toHaveBeenCalled()
})

test('a drag that changes nothing makes no edit', () => {
  const { onChange, cell, tool } = setup(wide)
  tool('erase')
  fireEvent.mouseDown(cell(2, 1))
  fireEvent.mouseEnter(cell(3, 1), held)
  fireEvent.mouseUp(window)
  expect(onChange).not.toHaveBeenCalled()
})

test('an erase drag takes one thing off each cell it crosses', () => {
  const { onChange, cell, tool } = setup({
    ...wide,
    objects: [
      { kind: 'enemy', x: 1, y: 1 },
      { kind: 'chest', x: 3, y: 1 },
      { kind: 'key', x: 4, y: 2 },
    ],
  })
  tool('erase')
  fireEvent.mouseDown(cell(1, 1))
  fireEvent.mouseEnter(cell(3, 1), held)
  // Back over a cell already erased, which stays as it is.
  fireEvent.mouseEnter(cell(1, 1), held)
  fireEvent.mouseUp(window)
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(onChange.mock.lastCall?.[0].objects).toEqual([
    { kind: 'key', x: 4, y: 2 },
  ])
})

test('dragging with the select tool paints nothing', () => {
  const { onChange, cell } = setup(wide)
  fireEvent.mouseDown(cell(2, 1))
  fireEvent.mouseEnter(cell(3, 1), held)
  fireEvent.mouseUp(window)
  expect(onChange).not.toHaveBeenCalled()
})

test('a drag released outside the window ends when the pointer comes back', () => {
  const { onChange, cell, tool } = setup(keyed)
  tool('erase')
  fireEvent.mouseDown(cell(1, 1))
  fireEvent.mouseEnter(cell(2, 1), held)
  fireEvent.mouseLeave(screen.getByRole('grid'))
  // Back with no button down: the release was missed.
  fireEvent.mouseEnter(cell(3, 1))
  fireEvent.mouseEnter(cell(4, 1))
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(keysAt(onChange.mock.lastCall?.[0])).toEqual([3, 4])
})

// The kit's gameplay objects, as the place panel lists them.
const OBJECTS: Placeable[] = [
  {
    kind: 'enemy',
    layer: 'object',
    tiles: [85],
    size: [1, 1],
    blocking: false,
  },
  { kind: 'key', layer: 'object', tiles: [86], size: [1, 1], blocking: false },
]

// Picks a piece in the place panel.
async function choose(name: string) {
  fireEvent.click(await screen.findByRole('button', { name: 'place' }))
  fireEvent.click(
    within(screen.getByRole('dialog')).getByRole('button', { name }),
  )
}

test('places, moves, and erases objects, one per cell', async () => {
  // So the sheet the panel's icons load is one that loads.
  const room: GameMap = {
    ...start,
    width: 5,
    tiles: [
      [1, 2, 1, 1, 1],
      [1, 0, 0, 0, 1],
      [1, 1, 1, 1, 1],
    ],
  }
  stubCanvas(null)
  vi.mocked(client.drawMap).mockResolvedValue({
    ...drawingOf(room),
    placeables: OBJECTS,
  })
  const { onChange, cell, tool } = setup(room)
  await choose('enemy')
  fireEvent.click(cell(2, 1))
  expect(cell(2, 1).textContent).toBe('E')

  // A taken cell takes no other object.
  await choose('key')
  fireEvent.click(cell(2, 1))
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't place there: (2, 1) · floor · enemy is in the way.",
  )

  // A move onto a taken cell selects that object instead.
  tool('select')
  fireEvent.click(cell(1, 1))
  expect(cell(1, 1).getAttribute('aria-selected')).toBe('true')
  fireEvent.click(cell(2, 1))
  expect(cell(2, 1).getAttribute('aria-selected')).toBe('true')
  fireEvent.click(cell(3, 1))
  expect(cell(3, 1).textContent).toBe('E')
  expect(cell(2, 1).textContent).toBe('')

  tool('erase')
  fireEvent.click(cell(3, 1))
  expect(onChange.mock.lastCall?.[0].objects).toEqual([
    { kind: 'player_spawn', x: 1, y: 1 },
  ])
})

// A 6x5 floor with a 3x2 house at (1, 1), its door at (2, 2).
const village: GameMap = {
  ...start,
  width: 6,
  height: 5,
  tiles: Array.from({ length: 5 }, () => [0, 0, 0, 0, 0, 0]),
  objects: [{ kind: 'player_spawn', x: 0, y: 0 }],
  buildings: [{ kind: 'house', x: 1, y: 1, width: 3, height: 2, door: 1 }],
}

test('selects, moves, and erases a house as one thing', () => {
  const { onChange, cell, tool } = setup(village)
  expect(cell(1, 1).getAttribute('aria-label')).toBe('(1, 1) · floor · house')
  expect(cell(2, 2).getAttribute('aria-label')).toBe(
    '(2, 2) · floor · house door',
  )

  // Clicking any cell of it selects the whole house.
  fireEvent.click(cell(3, 1))
  for (const [x, y] of [
    [1, 1],
    [2, 1],
    [3, 2],
  ])
    expect(cell(x, y).getAttribute('aria-selected')).toBe('true')
  expect(cell(4, 1).getAttribute('aria-selected')).toBe('false')

  // The grabbed cell lands where the house is moved to.
  fireEvent.click(cell(4, 2))
  expect(onChange.mock.lastCall?.[0].buildings).toEqual([
    { ...village.buildings[0], x: 2, y: 2 },
  ])
  expect(cell(1, 1).getAttribute('aria-label')).toBe('(1, 1) · floor')

  tool('erase')
  fireEvent.click(cell(4, 3))
  expect(onChange.mock.lastCall?.[0].buildings).toEqual([])
})

test('hovering Erase dims what a click would remove, and names it', () => {
  const { cell, tool, container } = setup({
    ...wide,
    objects: [{ kind: 'chest', x: 2, y: 1 }],
    decor: [{ kind: 'sunflower', x: 2, y: 1 }],
  })
  const erased = () => container.querySelectorAll('.drag-ghost.erase')
  const status = () => screen.getByRole('status').textContent
  tool('erase')
  // The object goes before the decor under it.
  fireEvent.mouseEnter(cell(2, 1))
  expect(erased()).toHaveLength(1)
  expect(status()).toContain('(2, 1) · floor · chest · erase chest')
  fireEvent.mouseEnter(cell(1, 0))
  expect(erased()).toHaveLength(1)
  expect(status()).toContain('erase door')
  fireEvent.mouseEnter(cell(3, 2))
  expect(erased()).toHaveLength(0)
  expect(status()).toContain('nothing to erase')
  // A drag erases the chest, then shows nothing more on the cell it went over.
  fireEvent.mouseDown(cell(2, 1))
  fireEvent.mouseEnter(cell(2, 1), held)
  expect(erased()).toHaveLength(0)
  expect(status()).toContain('nothing to erase')
  fireEvent.mouseUp(window)
})

test('hovering Erase on a house dims all of it', () => {
  const { cell, tool, container } = setup(village)
  tool('erase')
  fireEvent.mouseEnter(cell(3, 2))
  expect(container.querySelectorAll('.drag-ghost.erase')).toHaveLength(6)
  expect(screen.getByRole('status').textContent).toContain('erase house 3×2')
})

test('an object moves into a pen yard', () => {
  const farm = {
    ...village,
    buildings: [{ kind: 'pen', x: 1, y: 1, width: 4, height: 3, door: 1 }],
  } satisfies GameMap
  const { onChange, cell } = setup(farm)
  fireEvent.click(cell(0, 0))
  fireEvent.click(cell(2, 2))
  expect(onChange.mock.lastCall?.[0].objects).toEqual([
    { kind: 'player_spawn', x: 2, y: 2 },
  ])
})

test('hovering a cell shows its position and contents', () => {
  const { cell } = setup()
  const status = screen.getByRole('status')
  expect(status.textContent).toContain('Hover a cell')
  expect(status.textContent).toContain('4 × 3')
  fireEvent.mouseEnter(cell(1, 0))
  expect(status.textContent).toContain('(1, 0) · door')
  fireEvent.mouseEnter(cell(1, 1))
  expect(status.textContent).toContain('(1, 1) · floor · player spawn')
})

// jsdom loads no images and has no canvas, so these stand in for both. `context` decides
// whether the canvas can paint.
function stubCanvas(
  context: object | null = { drawImage: vi.fn(), clearRect: vi.fn() },
) {
  vi.stubGlobal(
    'Image',
    class {
      onload: (() => void) | null = null
      set src(_: string) {
        queueMicrotask(() => this.onload?.())
      }
    },
  )
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
    context as CanvasRenderingContext2D | null,
  )
  return context
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

// Whether the map's frame shows, rather than waiting for the kit's tiles.
const frameShown = () =>
  document.querySelector<HTMLElement>('.map-frame')!.style.opacity !== '0'

// The canvas behind the map cells. Tool icons have canvases of their own.
const mapCanvas = () =>
  document.querySelector<HTMLCanvasElement>('.map-frame canvas')

// Waits until the canvas has painted, which turns the cell colors off.
const painted = (cell: HTMLElement) =>
  waitFor(() => expect(cell.style.background).toBe(''))

// A drawing for `start` with a two-row top wall, so the cells sit one row down.
function drawingOf(map: GameMap): Drawing {
  const rows = map.height + 1
  return {
    width: map.width,
    height: rows,
    shift: 1,
    tile_size: 16,
    columns: 12,
    floor: Array.from({ length: rows }, () => Array(map.width).fill(48)),
    decor: Array.from({ length: rows }, () => Array(map.width).fill(null)),
    scenery: Array.from({ length: rows }, () => Array(map.width).fill(null)),
    walls: Array.from({ length: rows }, () => Array(map.width).fill(null)),
    objects: map.objects.map((o) => ({ ...o, y: o.y + 1, tile: 85 })),
    // A three-tile door, like a fence opening, and one tile for each other tool.
    tools: {
      floor: [48],
      wall: [25],
      door: [5, 48, 4],
      door_left: [7, 48, 6],
      player_spawn: [85],
    },
    prop_sizes: {},
    placeables: [],
    zones: [],
  }
}

test('draws the kit tiles under the cells once they arrive', async () => {
  const context = stubCanvas() as { drawImage: ReturnType<typeof vi.fn> }
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const { cell } = setup()
  expect(client.drawMap).toHaveBeenCalledWith('dungeon', start, [])

  const canvas = await waitFor(() => {
    const found = mapCanvas()
    expect(found).not.toBeNull()
    return found!
  })
  // The canvas holds 16px tiles and is shown at 32px per cell.
  expect([canvas.width, canvas.height]).toEqual([4 * 16, 4 * 16])
  expect(canvas.style.width).toBe('128px')
  // Once painted, the spawn is a kit tile, so its cell has no marker and no color.
  await painted(cell(1, 1))
  // The cells sit one row down, under the extra top-wall row.
  expect(screen.getByRole('grid').parentElement!.style.paddingTop).toBe('32px')
  expect(cell(1, 1).textContent).toBe('')
  expect(context.drawImage).toHaveBeenCalled()
  // Cells still name their contents.
  expect(cell(1, 1).getAttribute('aria-label')).toBe(
    '(1, 1) · floor · player spawn',
  )
})

test('edits still work over the kit tiles, and each edit is drawn again', async () => {
  stubCanvas()
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const { onChange, cell, tool } = setup()
  await painted(cell(2, 1))
  tool('erase')
  fireEvent.click(cell(1, 0))
  expect(onChange).toHaveBeenCalledTimes(1)
  const [edited] = onChange.mock.lastCall!
  await waitFor(() =>
    expect(client.drawMap).toHaveBeenLastCalledWith('dungeon', edited, []),
  )

  tool('select')
  fireEvent.click(cell(1, 1))
  fireEvent.click(cell(2, 1))
  expect(onChange.mock.lastCall![0].objects).toEqual([
    { kind: 'player_spawn', x: 2, y: 1 },
  ])
})

test('without the kit tiles, cells keep their colors and markers', async () => {
  const { cell } = setup()
  await waitFor(() => expect(client.drawMap).toHaveBeenCalled())
  expect(mapCanvas()).toBeNull()
  expect(cell(1, 1).textContent).toBe('P')
  expect(cell(0, 0).style.background).not.toBe('')
  expect(frameShown()).toBe(true)
})

test('the map stays hidden until its first drawing paints, so its colors never flash', async () => {
  stubCanvas()
  let draw: (drawing: Drawing) => void = () => {}
  vi.mocked(client.drawMap).mockReturnValue(
    new Promise((resolve) => (draw = resolve)),
  )
  const { cell } = setup()
  expect(frameShown()).toBe(false)
  expect(
    document.querySelector<HTMLElement>('.map-frame')!.style.pointerEvents,
  ).toBe('none')
  await act(async () => draw(drawingOf(start)))
  await painted(cell(2, 1))
  expect(frameShown()).toBe(true)
})

test('an edit shows at once, in color for tiles and optimistically for objects, until its drawing arrives', async () => {
  const context = stubCanvas() as { drawImage: ReturnType<typeof vi.fn> }
  let release = () => {}
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => {
    if (map !== start) await new Promise<void>((r) => (release = r))
    return drawingOf(map)
  })
  const { cell, tool } = setup()
  await painted(cell(2, 1))

  tool('erase')
  fireEvent.click(cell(1, 0))
  expect(cell(1, 0).style.background).not.toBe('') // The door closed to wall, in color.
  expect(cell(1, 1).style.background).toBe('') // Unchanged cells stay tiles.

  context.drawImage.mockClear()
  tool('select')
  fireEvent.click(cell(1, 1))
  fireEvent.click(cell(2, 1))
  // Moving an object projects its sprite onto the canvas immediately without flashing a marker.
  expect(cell(2, 1).textContent).toBe('')
  expect(cell(2, 1).style.background).toBe('')
  expect(cell(1, 1).style.background).toBe('')
  expect(context.drawImage).toHaveBeenCalledWith(
    expect.anything(),
    (85 % 12) * 16,
    Math.floor(85 / 12) * 16,
    16,
    16,
    2 * 16,
    (1 + 1) * 16,
    16,
    16,
  )

  release()
  await painted(cell(1, 0))
  expect(cell(2, 1).textContent).toBe('')
})

test('a door inside the room stays visible, since the kit draws it as floor', async () => {
  const context = stubCanvas() as { clearRect: ReturnType<typeof vi.fn> }
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const tiles = [
    [1, 2, 1, 1],
    [1, 0, 2, 1],
    [1, 1, 1, 1],
  ] satisfies GameMap['tiles']
  const { cell } = setup({ ...start, tiles })
  // Wait until the canvas has painted the map, so the cell isn't colored only because the
  // canvas is behind. The map canvas clears its whole 4×4-tile area; tool icons clear one row.
  const mapPaints = () =>
    context.clearRect.mock.calls.filter((args) => args[3] === 4 * 16).length
  await waitFor(() => expect(mapPaints()).toBe(1))
  await waitFor(() => expect(cell(1, 1).style.background).toBe(''))
  expect(cell(2, 1).style.background).not.toBe('')
})

test('a door goes only on the map edge, and tile tools preview the cell they paint', async () => {
  stubCanvas()
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const { cell, tool, onChange, container } = setup()
  await waitFor(() => expect(mapCanvas()).not.toBeNull())
  const ghosts = () => container.querySelectorAll('.drag-ghost')
  const blocked = () => container.querySelectorAll('.drag-ghost.blocked')

  tool('door')
  fireEvent.mouseEnter(cell(2, 1))
  expect(screen.getByRole('status').textContent).toContain(
    '(2, 1) · floor · paint door',
  )
  expect([ghosts().length, blocked().length]).toEqual([1, 1])
  expect(container.querySelector('.place-sprite')).not.toBeNull()
  fireEvent.mouseDown(cell(2, 1))
  fireEvent.mouseUp(window)
  fireEvent.click(cell(2, 1))
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByRole('alert').textContent).toContain(
    "Can't put a door there",
  )

  // On a side wall the opening runs down it, centered on the cell.
  fireEvent.mouseEnter(cell(0, 1))
  const sprite = container.querySelector<HTMLElement>('.place-sprite')!
  expect([sprite.style.left, sprite.style.top]).toEqual(['0px', '0px'])

  // Next to a corner, its frame would cover the corner.
  fireEvent.mouseEnter(cell(2, 0))
  expect(blocked()).toHaveLength(1)
  fireEvent.click(cell(2, 0))
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByRole('alert').textContent).toContain(
    'a door goes on a straight run of wall, away from corners',
  )
})

test('if the canvas cannot paint, cells keep their colors and markers', async () => {
  stubCanvas(null)
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const { cell } = setup()
  await waitFor(() => expect(mapCanvas()).not.toBeNull())
  await waitFor(() =>
    expect(HTMLCanvasElement.prototype.getContext).toHaveBeenCalled(),
  )
  expect(cell(1, 1).textContent).toBe('P')
  expect(cell(1, 1).style.background).not.toBe('')
})

// The loaded sheet is kept for the whole page, so the sheet tests load a fresh editor module.
// Its sheet loads never finish unless the test says so; `loads` holds each one started.
async function freshEditor() {
  vi.resetModules()
  const fresh = await import('../../api/client')
  const { default: Editor } = await import('./MapEditor')
  const loads: { onerror: (() => void) | null }[] = []
  vi.stubGlobal(
    'Image',
    class {
      onerror: (() => void) | null = null
      set src(_: string) {
        loads.push(this)
      }
    },
  )
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
    {} as CanvasRenderingContext2D,
  )
  vi.mocked(fresh.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const show = (map: GameMap) => (
    <Editor map={map} kit="dungeon" onChange={() => {}} />
  )
  const { rerender } = render(show(start))
  return { fresh, loads, show, rerender }
}

test('redraws share one sheet load, and a failed load is tried again', async () => {
  const { fresh, loads, show, rerender } = await freshEditor()
  await waitFor(() => expect(loads).toHaveLength(1))

  rerender(show({ ...start, objects: [] }))
  await waitFor(() => expect(fresh.drawMap).toHaveBeenCalledTimes(2))
  await new Promise((r) => setTimeout(r)) // Lets the second draw reach the canvas.
  expect(loads).toHaveLength(1)

  loads[0].onerror!()
  rerender(show(start))
  await waitFor(() => expect(loads).toHaveLength(2))
})

test('a stalled sheet load is dropped after a while, so a later redraw tries again', async () => {
  vi.useFakeTimers()
  // Lets the draw replies arrive and the canvas start its load.
  const settle = () => act(() => vi.advanceTimersByTimeAsync(0))
  const { loads, show, rerender } = await freshEditor()
  await settle()
  expect(loads).toHaveLength(1)

  await act(() => vi.advanceTimersByTimeAsync(9_000))
  rerender(show({ ...start, objects: [] }))
  await settle()
  expect(loads).toHaveLength(1) // Still waiting on the first load.

  await act(() => vi.advanceTimersByTimeAsync(1_000))
  rerender(show(start))
  await settle()
  expect(loads).toHaveLength(2)
})

test('outlines the cell it is asked to point out, and scrolls to it', () => {
  const scroll = vi.fn()
  Element.prototype.scrollIntoView = scroll
  render(
    <MapEditor
      map={start}
      kit="dungeon"
      onChange={() => {}}
      highlight={{ x: 2, y: 1 }}
    />,
  )
  const cells = screen.getAllByRole('gridcell')
  expect(cells[1 * start.width + 2].style.boxShadow).not.toBe('')
  expect(cells.filter((c) => c.style.boxShadow !== '')).toHaveLength(1)
  // A big map scrolls, so the cell is brought into view.
  expect(scroll.mock.contexts).toEqual([cells[1 * start.width + 2]])
  delete (Element.prototype as Partial<Element>).scrollIntoView
})

test('the tool buttons show the kit tiles once a drawing says what they are', async () => {
  const context = stubCanvas() as { drawImage: ReturnType<typeof vi.fn> }
  let arrive!: (drawing: Drawing) => void
  vi.mocked(client.drawMap).mockReturnValue(new Promise((r) => (arrive = r)))
  setup()
  const button = (name: string) => screen.getByRole('button', { name })
  // Until then, colors.
  expect(button('door').querySelector('canvas')).toBeNull()

  await act(async () => arrive(drawingOf(start)))
  await waitFor(() =>
    expect(button('door').querySelector('canvas')?.style.display).toBe('block'),
  )
  // The door is a three-tile opening, drawn side by side from the sheet.
  const door = button('door').querySelector('canvas')!
  expect([door.width, door.height]).toEqual([3 * 16, 16])
  // Tile 5 is row 0, column 5 of the 12-column sheet.
  expect(context.drawImage).toHaveBeenCalledWith(
    expect.anything(),
    5 * 16,
    0,
    16,
    16,
    0,
    0,
    16,
    16,
  )
})

test('a drawing without tool tiles keeps the colored tools', async () => {
  stubCanvas()
  // As an older backend sends it, before `tools` existed.
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => {
    const { tools: _tools, ...drawing } = drawingOf(map)
    return drawing as Drawing
  })
  const { cell } = setup()
  await painted(cell(2, 1))
  expect(
    screen.getByRole('button', { name: 'door' }).querySelector('canvas'),
  ).toBeNull()
})

// A farm by the woods: a forest map in a kit that draws ground.
const farm: GameMap = {
  ...village,
  boundary: 'forest',
  decor: [{ kind: 'sunflower', x: 5, y: 4 }],
  props: [],
  zones: [],
}
const farmDrawing = (map: GameMap): Drawing => {
  const drawing = drawingOf(map)
  return {
    ...drawing,
    tools: {
      ...drawing.tools,
      grass: [1],
      dirt: [2],
      tilled: [3],
    },
  }
}

test('a kit with ground offers ground brushes', async () => {
  stubCanvas()
  vi.mocked(client.drawMap).mockImplementation(async (_, map) =>
    farmDrawing(map),
  )
  const { onChange, cell, tool } = setup(farm)
  await screen.findByRole('button', { name: 'dirt' })
  expect(screen.getByRole('button', { name: 'grass' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'tilled' })).toBeTruthy()

  // A dirt drag lays dirt.
  tool('dirt')
  fireEvent.mouseDown(cell(3, 4))
  fireEvent.mouseEnter(cell(5, 4), held)
  fireEvent.mouseUp(window)
  const painted = onChange.mock.lastCall?.[0]
  expect(painted.ground[4]).toEqual([0, 0, 0, 1, 1, 1])
  expect(painted.tiles[4]).toEqual([0, 0, 0, 0, 0, 0])
  expect(cell(4, 4).getAttribute('aria-label')).toBe('(4, 4) · floor · dirt')
})

test("a ground brush doesn't open the map's edge", async () => {
  stubCanvas()
  vi.mocked(client.drawMap).mockImplementation(async (_, map) =>
    farmDrawing(map),
  )
  const { container, onChange, cell, tool } = setup({
    ...farm,
    tiles: farm.tiles.with(0, [1, 1, 1, 1, 1, 1]),
  })
  await screen.findByRole('button', { name: 'dirt' })
  tool('dirt')
  fireEvent.mouseEnter(cell(2, 0))
  expect(container.querySelectorAll('.drag-ghost.blocked')).toHaveLength(1)
  fireEvent.click(cell(2, 0))
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't paint there: the map's edge stays wall. Grow or Shrink moves it.",
  )
})

test('a kit without ground offers no ground brushes', async () => {
  stubCanvas()
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const { cell } = setup({ ...village, boundary: 'forest' })
  await painted(cell(0, 0))
  expect(screen.queryByRole('button', { name: 'grass' })).toBeNull()
  expect(screen.getByRole('button', { name: 'grow' })).toBeTruthy()
})

test('selects and moves a piece of decor on its own', () => {
  const { onChange, cell } = setup(farm)
  // A bare cell selects nothing.
  fireEvent.click(cell(4, 3))
  expect(
    screen.getAllByRole('gridcell').some((c) => c.ariaSelected === 'true'),
  ).toBe(false)
  fireEvent.click(cell(5, 4))
  expect(cell(5, 4).ariaSelected).toBe('true')
  fireEvent.click(cell(4, 3))
  expect(onChange.mock.lastCall?.[0].decor).toEqual([
    { kind: 'sunflower', x: 4, y: 3 },
  ])
})

test('a blocked move of one thing says why, and keeps it selected', () => {
  const { onChange, cell } = setup(farm)
  fireEvent.click(cell(1, 1))
  // The house would go past the right edge.
  fireEvent.click(cell(4, 3))
  expect(onChange).not.toHaveBeenCalled()
  expect(cell(1, 1).ariaSelected).toBe('true')
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't move there: it would go off the map.",
  )
})

test('decor moves onto open floor only, and a house cannot land on it', () => {
  const { onChange, cell } = setup(farm)
  // Clicking the house with decor selected selects the house instead.
  fireEvent.click(cell(5, 4))
  fireEvent.click(cell(1, 1))
  expect(onChange).not.toHaveBeenCalled()
  expect(cell(1, 1).ariaSelected).toBe('true')
  // The house cannot cover the flower.
  fireEvent.click(cell(3, 3))
  expect(onChange).not.toHaveBeenCalled()
})

test('clicking a tree inside a selected grove moves the grove', () => {
  const grove: GameMap = {
    ...farm,
    buildings: [],
    decor: [{ kind: 'pine', x: 2, y: 1, zone: 0 }],
    zones: [
      {
        kind: 'grove',
        cells: [
          [1, 1],
          [2, 1],
        ],
        reach: [],
      },
    ],
  }
  const { onChange, cell } = setup(grove)
  fireEvent.click(cell(1, 1))
  fireEvent.click(cell(2, 1))
  expect(onChange.mock.lastCall?.[0].decor).toEqual([
    { kind: 'pine', x: 3, y: 1, zone: 0 },
  ])
})

test('erase takes decor away, and does nothing on a bare cell', () => {
  const { onChange, cell, tool } = setup(farm)
  tool('erase')
  fireEvent.click(cell(4, 3))
  expect(onChange).not.toHaveBeenCalled()
  fireEvent.click(cell(5, 4))
  expect(onChange.mock.lastCall?.[0].decor).toEqual([])
})

test('the layer toggles hide layers of the drawing', async () => {
  const context = stubCanvas() as { drawImage: ReturnType<typeof vi.fn> }
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => ({
    ...drawingOf(map),
    walls: drawingOf(map).walls.map((row) => row.map(() => 7)),
  }))
  const { cell } = setup(farm)
  await painted(cell(0, 0))
  // Tile 7 is row 0, column 7 of the sheet: the walls.
  const walls = () =>
    context.drawImage.mock.calls.filter((call) => call[1] === 7 * 16).length
  expect(walls()).toBeGreaterThan(0)
  context.drawImage.mockClear()
  fireEvent.click(screen.getByRole('checkbox', { name: 'structures' }))
  await waitFor(() => expect(context.drawImage).toHaveBeenCalled())
  expect(walls()).toBe(0)
  expect(screen.queryByRole('checkbox', { name: 'zones' })).toBeNull()
})

test('hiding structures hides a door inside the room too', async () => {
  stubCanvas()
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const tiles = village.tiles.map((row) => [...row])
  tiles[3][3] = 2
  const { cell } = setup({ ...village, tiles })
  await painted(cell(0, 0))
  expect(cell(3, 3).style.background).not.toBe('')
  fireEvent.click(screen.getByRole('checkbox', { name: 'structures' }))
  expect(cell(3, 3).style.background).toBe('')
})

test('the toggles hide layers from the colors drawn while the sheet is missing', () => {
  const tiles = village.tiles.map((row) => [...row])
  tiles[2][4] = 1
  const { cell } = setup({ ...village, tiles })
  const wall = cell(4, 2).style.background
  expect(wall).not.toBe(cell(1, 3).style.background)
  fireEvent.click(screen.getByRole('checkbox', { name: 'structures' }))
  expect(cell(4, 2).style.background).toBe(cell(1, 3).style.background)
  fireEvent.click(screen.getByRole('checkbox', { name: 'ground' }))
  expect(cell(4, 2).style.background).toBe('')
  expect(cell(1, 3).style.background).toBe('')
})

// jsdom lays nothing out, so the map area has no size unless a test gives it one.
// The area's size; `scrollbars` is how much of it they take, while the map overflows.
function areaSize(width: number, height: number, scrollbars = 0) {
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(width)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(height)
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(
    width - scrollbars,
  )
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(
    height - scrollbars,
  )
}

const cellSize = () => screen.getAllByRole('gridcell')[0].style.width
const zoomField = () => screen.getByLabelText<HTMLInputElement>('Zoom level')
const zoomLevel = () => `${zoomField().value}%`

test('the zoom buttons step the cell size up and down, to their limits', () => {
  setup()
  expect(cellSize()).toBe('32px')
  expect(zoomLevel()).toBe('100%')
  const zoomIn = screen.getByRole('button', { name: 'Zoom in' })
  const zoomOut = screen.getByRole('button', { name: 'Zoom out' })
  fireEvent.click(zoomIn)
  expect(cellSize()).toBe('48px')
  expect(zoomLevel()).toBe('150%')
  fireEvent.click(zoomIn)
  expect(cellSize()).toBe('64px')
  expect(zoomIn).toHaveProperty('disabled', true)
  for (let i = 0; i < 8; i++) fireEvent.click(zoomOut)
  expect(cellSize()).toBe('4px')
  expect(zoomOut).toHaveProperty('disabled', true)
  // The grid's columns follow the cell size.
  expect(screen.getByRole('grid').style.gridTemplateColumns).toBe(
    'repeat(4, 4px)',
  )
})

test('Ctrl or Cmd with the wheel zooms, and a plain wheel scrolls', () => {
  setup()
  const area = screen.getByRole('grid').closest('.map-area')!
  // fireEvent returns false when the default was prevented.
  expect(fireEvent.wheel(area, { deltaY: -100 })).toBe(true)
  expect(cellSize()).toBe('32px')
  expect(fireEvent.wheel(area, { deltaY: -100, ctrlKey: true })).toBe(false)
  expect(cellSize()).toBe('40px') // One notch zooms by a capped step.
  fireEvent.wheel(area, { deltaY: 100, metaKey: true })
  expect(cellSize()).toBe('32px')
})

test('small wheel steps, like a trackpad pinch, add up', () => {
  setup()
  const area = screen.getByRole('grid').closest('.map-area')!
  for (let i = 0; i < 10; i++)
    fireEvent.wheel(area, { deltaY: -2, ctrlKey: true })
  expect(cellSize()).toBe('39px')
})

test('a map opens fitted to the area', () => {
  // 4 × 3 cells, plus a row for a top wall, in 32px after the padding: 8px cells.
  areaSize(48 + 32, 48 + 32)
  setup()
  expect(cellSize()).toBe('8px')
  expect(zoomLevel()).toBe('25%')
})

test('fit leaves out the scrollbars, which the fitted map no longer needs', () => {
  areaSize(48 + 32, 48 + 32, 15)
  setup()
  expect(cellSize()).toBe('8px')
})

test('a small map opens at 100%, not bigger', () => {
  areaSize(2000, 2000)
  setup()
  expect(cellSize()).toBe('32px')
})

test('Fit shows the whole map again after zooming', () => {
  areaSize(48 + 64, 48 + 64)
  setup()
  expect(cellSize()).toBe('16px')
  fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }))
  expect(cellSize()).toBe('24px')
  fireEvent.click(screen.getByRole('button', { name: 'Fit' }))
  expect(cellSize()).toBe('16px')
})

test('a pointed-out cell is outlined and scrolled to when zoomed out', () => {
  const scroll = vi.fn()
  Element.prototype.scrollIntoView = scroll
  areaSize(48 + 32, 48 + 32) // Opens at 8px cells.
  render(
    <MapEditor
      map={start}
      kit="dungeon"
      onChange={() => {}}
      highlight={{ x: 2, y: 1 }}
    />,
  )
  const shown = screen.getAllByRole('gridcell')[1 * start.width + 2]
  expect(shown.style.width).toBe('8px')
  // Around the cell, since an outline inside would cover it.
  expect(shown.style.boxShadow).toBe('0 0 0 2px #d64545')
  expect(shown.style.zIndex).toBe('1')
  expect(scroll.mock.contexts).toEqual([shown])
  delete (Element.prototype as Partial<Element>).scrollIntoView
})

// Lays out a 500px area at the window's top left, with a map bigger than it `margin` pixels
// in from its corner, and lets the area keep a scroll position, which jsdom doesn't.
function layout(margin: number) {
  const area = screen.getByRole('grid').closest<HTMLElement>('.map-area')!
  const frame = area.querySelector<HTMLElement>('.map-frame')!
  const rect = (left: number, size: number) =>
    ({ left, top: left, width: size, height: size }) as DOMRect
  vi.spyOn(area, 'getBoundingClientRect').mockReturnValue(rect(0, 500))
  vi.spyOn(frame, 'getBoundingClientRect').mockReturnValue(rect(margin, 1000))
  let left = 0
  let top = 0
  Object.defineProperty(area, 'scrollLeft', {
    get: () => left,
    set: (v: number) => (left = v),
  })
  Object.defineProperty(area, 'scrollTop', {
    get: () => top,
    set: (v: number) => (top = v),
  })
  return area
}

test('zooming keeps the part of the map under the pointer in place', () => {
  setup()
  // The map is bigger than the area, so it can scroll. The 24px padding doesn't grow with
  // the zoom.
  const area = layout(24)
  fireEvent.wheel(area, {
    deltaY: -100,
    ctrlKey: true,
    clientX: 150,
    clientY: 150,
  })
  expect(cellSize()).toBe('40px')
  // The pointer was 126px into the map. At 1.25 times the size that part is 157.5px in, so
  // the area scrolls 31.5px to bring it back under the pointer.
  expect(area.scrollLeft).toBe(31.5)
  expect(area.scrollTop).toBe(31.5)
})

test('wheel events that come faster than renders all count', () => {
  setup()
  const area = screen.getByRole('grid').closest('.map-area')!
  const notch = () =>
    new WheelEvent('wheel', {
      deltaY: -100,
      ctrlKey: true,
      bubbles: true,
      cancelable: true,
    })
  // Both arrive before React draws again.
  act(() => {
    area.dispatchEvent(notch())
    area.dispatchEvent(notch())
  })
  expect(cellSize()).toBe('50px') // 32 × 1.25 × 1.25
})

test('Ctrl with the wheel over the tools zooms the map, not the page', () => {
  setup()
  const tools = screen.getByRole('toolbar')
  expect(fireEvent.wheel(tools, { deltaY: -100, ctrlKey: true })).toBe(false)
  expect(cellSize()).toBe('40px')
})

test('Fit uses the area, even when it starts below the fold', () => {
  // Stacked on a narrow screen, the side rail can push the map area past the window's bottom.
  areaSize(48 + 32, 48 + 32)
  vi.stubGlobal('innerHeight', 10)
  setup()
  expect(cellSize()).toBe('8px')
})

test('a wheel step too small to change the cell size does not redraw the grid', () => {
  const commits = vi.fn()
  render(
    <Profiler id="editor" onRender={commits}>
      <MapEditor map={start} kit="dungeon" onChange={() => {}} />
    </Profiler>,
  )
  const area = screen.getByRole('grid').closest('.map-area')!
  commits.mockClear()
  fireEvent.wheel(area, { deltaY: -1, ctrlKey: true }) // 32 × 1.01 still rounds to 32.
  expect(cellSize()).toBe('32px')
  expect(commits).not.toHaveBeenCalled()
  // Enough of them add up to a pixel, and that one redraws.
  for (let i = 0; i < 3; i++)
    fireEvent.wheel(area, { deltaY: -1, ctrlKey: true })
  expect(cellSize()).toBe('33px')
  expect(commits).toHaveBeenCalled()
})

// Open grass: two tilled cells with a crop, a flower, a chest, and a wall at the bottom right.
const field: GameMap = {
  width: 6,
  height: 3,
  boundary: 'wall',
  tiles: [
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 1],
  ],
  ground: [
    [2, 2, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
  ],
  objects: [{ kind: 'chest', x: 3, y: 0 }],
  buildings: [],
  animals: [],
  crops: [{ plant: 'wheat', stage: 2, x: 0, y: 0 }],
  decor: [{ kind: 'sunflower', x: 2, y: 0 }],
  props: [],
  zones: [],
}
const selectedCells = () =>
  screen
    .getAllByRole('gridcell')
    .filter((c) => c.ariaSelected === 'true')
    .map((c) => c.getAttribute('aria-label')?.split(' · ')[0])

function drag(
  cell: (x: number, y: number) => HTMLElement,
  from: [number, number],
  to: [number, number],
  keys = {},
) {
  fireEvent.mouseDown(cell(...from), keys)
  fireEvent.mouseEnter(cell(...to), held)
  fireEvent.mouseUp(window)
  fireEvent.click(cell(...to))
}

test('a select drag boxes everything in it, which then moves together as one edit', () => {
  const { onChange, cell } = setup(field)
  drag(cell, [0, 0], [3, 1])
  expect(selectedCells()).toEqual(['(0, 0)', '(1, 0)', '(2, 0)', '(3, 0)'])
  expect(onChange).not.toHaveBeenCalled()
  // The move is measured from where the box began, (0, 0).
  fireEvent.click(cell(1, 1))
  expect(onChange).toHaveBeenCalledTimes(1)
  const moved = onChange.mock.lastCall?.[0]
  expect(moved.objects).toEqual([{ kind: 'chest', x: 4, y: 1 }])
  expect(moved.decor).toEqual([{ kind: 'sunflower', x: 3, y: 1 }])
  expect(moved.crops[0]).toMatchObject({ x: 1, y: 1 })
  expect(moved.ground[1]).toEqual([0, 2, 2, 0, 0, 0])
  expect(selectedCells()).toEqual([])
})

test('a blocked move leaves the map and the selection as they are', () => {
  const { onChange, cell } = setup(field)
  drag(cell, [0, 0], [3, 0])
  fireEvent.click(cell(3, 0))
  // The chest would land on the wall, and the editor says so.
  fireEvent.click(cell(5, 2))
  expect(onChange).not.toHaveBeenCalled()
  expect(selectedCells()).toHaveLength(4)
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't move there: (5, 2) · wall is in the way.",
  )
  // The flower would go off the map.
  fireEvent.click(cell(0, 1))
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't move there: it would go off the map.",
  )
  // The next click clears it.
  fireEvent.click(cell(3, 0))
  expect(screen.queryByRole('alert')).toBeNull()
  // A box with nothing in it selects nothing.
  drag(cell, [3, 1], [4, 2])
  expect(selectedCells()).toEqual([])
})

test('Shift, Ctrl, or Cmd adds things to the selection, or takes them out', () => {
  const { onChange, cell } = setup(field)
  fireEvent.click(cell(3, 0))
  fireEvent.click(cell(2, 0), { shiftKey: true })
  fireEvent.click(cell(0, 0), { ctrlKey: true })
  expect(selectedCells()).toEqual(['(0, 0)', '(2, 0)', '(3, 0)'])
  // On a Mac, Control-click comes as a context menu instead.
  fireEvent.contextMenu(cell(2, 0), { ctrlKey: true })
  expect(selectedCells()).toEqual(['(0, 0)', '(3, 0)'])
  fireEvent.click(cell(2, 0), { metaKey: true })
  expect(selectedCells()).toEqual(['(0, 0)', '(2, 0)', '(3, 0)'])
  fireEvent.click(cell(2, 0), { metaKey: true })
  expect(selectedCells()).toEqual(['(0, 0)', '(3, 0)'])
  // A box with Shift adds what it holds.
  drag(cell, [1, 0], [2, 1], { shiftKey: true })
  expect(selectedCells()).toEqual(['(0, 0)', '(1, 0)', '(2, 0)', '(3, 0)'])
  // Taking out the grab point, (2, 0), left none, so the Shift box set it where it began,
  // (1, 0): moving from there to (4, 1) would take the chest off the map.
  fireEvent.click(cell(4, 1))
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't move there: it would go off the map.",
  )
  // Begun on a free cell, a drag draws a new box instead of carrying the selection.
  drag(cell, [0, 1], [3, 0])
  fireEvent.click(cell(1, 0), { shiftKey: true })
  fireEvent.click(cell(1, 0), { shiftKey: true })
  // The move is measured from the last thing clicked in: the tilled cell at (1, 0).
  fireEvent.click(cell(1, 1))
  expect(onChange).toHaveBeenCalledTimes(1)
  const moved = onChange.mock.lastCall?.[0]
  expect(moved.objects).toEqual([{ kind: 'chest', x: 3, y: 1 }])
  expect(moved.ground[1]).toEqual([2, 2, 0, 0, 0, 0])
})

test('a plain click on something outside the selection selects just that', () => {
  const { cell } = setup(field)
  drag(cell, [0, 0], [2, 0])
  fireEvent.click(cell(3, 0))
  expect(selectedCells()).toEqual(['(3, 0)'])
})

test('picking erase erases the whole selection as one edit', () => {
  const { onChange, cell, tool } = setup(field)
  drag(cell, [0, 0], [3, 0])
  tool('erase')
  expect(onChange).toHaveBeenCalledTimes(1)
  const erased = onChange.mock.lastCall?.[0]
  expect(erased).toMatchObject({ objects: [], decor: [], crops: [] })
  expect(erased.ground[0]).toEqual([0, 0, 0, 0, 0, 0])
})

test('clicking decor with a group selected selects the decor instead of moving onto it', () => {
  const { onChange, cell } = setup(field)
  drag(cell, [3, 0], [4, 1])
  expect(selectedCells()).toEqual(['(3, 0)'])
  fireEvent.click(cell(3, 0))
  fireEvent.click(cell(2, 0))
  expect(onChange).not.toHaveBeenCalled()
  expect(selectedCells()).toEqual(['(2, 0)'])
})

test('a Shift box released outside the window still adds to the selection', () => {
  const { onChange, cell } = setup(field)
  fireEvent.click(cell(3, 0))
  fireEvent.mouseDown(cell(0, 0), { shiftKey: true })
  fireEvent.mouseEnter(cell(1, 1), held)
  // Back on the map with the button up, and no mouseup seen.
  fireEvent.mouseEnter(cell(1, 1), { buttons: 0 })
  expect(selectedCells()).toEqual(['(0, 0)', '(1, 0)', '(3, 0)'])
  // The chest is still the grab point, and the next click isn't swallowed.
  fireEvent.click(cell(4, 1))
  expect(onChange).toHaveBeenCalledTimes(1)
  const moved = onChange.mock.lastCall?.[0]
  expect(moved.objects).toEqual([{ kind: 'chest', x: 4, y: 1 }])
  expect(moved.ground[1]).toEqual([0, 2, 2, 0, 0, 0])
})

test('a box begun on a free cell moves from there, and a click there does nothing', () => {
  const { onChange, cell } = setup(field)
  drag(cell, [4, 1], [2, 0])
  expect(selectedCells()).toEqual(['(2, 0)', '(3, 0)'])
  fireEvent.click(cell(4, 1))
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(selectedCells()).toEqual(['(2, 0)', '(3, 0)'])
  fireEvent.click(cell(3, 2))
  expect(onChange).toHaveBeenCalledTimes(1)
  const moved = onChange.mock.lastCall?.[0]
  expect(moved.objects).toEqual([{ kind: 'chest', x: 2, y: 1 }])
  expect(moved.decor).toEqual([{ kind: 'sunflower', x: 1, y: 1 }])
})

test('a box begun on a house it leaves out lets a click there select the house', () => {
  const { onChange, cell } = setup(farm)
  drag(cell, [2, 1], [5, 4])
  expect(selectedCells()).toEqual(['(5, 4)'])
  fireEvent.click(cell(2, 1))
  expect(onChange).not.toHaveBeenCalled()
  expect(cell(1, 1).ariaSelected).toBe('true')
  expect(cell(5, 4).ariaSelected).toBe('false')
})

// Where a dragged selection would land, and which of those cells are red.
const ghosts = (container: HTMLElement) =>
  Array.from(container.querySelectorAll<HTMLElement>('.drag-ghost')).map(
    (g) =>
      `${parseInt(g.style.left) / 32},${parseInt(g.style.top) / 32}${g.classList.contains('blocked') ? ' blocked' : ''}`,
  )

test('dragging a selected thing moves it where it is dropped, as one edit', () => {
  const { onChange, cell, container } = setup(field)
  fireEvent.click(cell(3, 0))
  fireEvent.mouseDown(cell(3, 0))
  fireEvent.mouseEnter(cell(4, 1), held)
  expect(ghosts(container)).toEqual(['4,1'])
  expect(onChange).not.toHaveBeenCalled()
  fireEvent.mouseUp(window)
  fireEvent.click(cell(4, 1))
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(onChange.mock.lastCall?.[0].objects).toEqual([
    { kind: 'chest', x: 4, y: 1 },
  ])
  expect(ghosts(container)).toEqual([])
  expect(selectedCells()).toEqual([])
})

test('dragging any piece of a selection carries all of it from there', () => {
  const { onChange, cell } = setup(field)
  drag(cell, [0, 0], [3, 0])
  drag(cell, [1, 0], [1, 1])
  expect(onChange).toHaveBeenCalledTimes(1)
  const moved = onChange.mock.lastCall?.[0]
  expect(moved.objects).toEqual([{ kind: 'chest', x: 3, y: 1 }])
  expect(moved.decor).toEqual([{ kind: 'sunflower', x: 2, y: 1 }])
  expect(moved.crops[0]).toMatchObject({ x: 0, y: 1 })
  expect(moved.ground[1]).toEqual([2, 2, 0, 0, 0, 0])
})

test('a selected house drags whole, the pressed cell landing on the drop', () => {
  const { onChange, cell } = setup(village)
  fireEvent.click(cell(3, 1))
  drag(cell, [1, 1], [2, 2])
  expect(onChange.mock.lastCall?.[0].buildings).toEqual([
    { ...village.buildings[0], x: 2, y: 2 },
  ])
})

test("a blocked drop shows red where it can't land, and leaves everything", () => {
  const { onChange, cell, container } = setup(field)
  drag(cell, [0, 0], [3, 0])
  fireEvent.mouseDown(cell(3, 0))
  fireEvent.mouseEnter(cell(5, 2), held)
  // The chest would land on the wall.
  expect(ghosts(container)).toEqual(['5,2 blocked', '4,2', '2,2', '2,2', '3,2'])
  fireEvent.mouseUp(window)
  expect(onChange).not.toHaveBeenCalled()
  expect(selectedCells()).toHaveLength(4)
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't move there: (5, 2) · wall is in the way.",
  )
})

test('Esc, leaving the map, or dropping where it began cancels a drag', () => {
  const { onChange, cell, container } = setup(field)
  fireEvent.click(cell(3, 0))
  fireEvent.mouseDown(cell(3, 0))
  fireEvent.mouseEnter(cell(4, 1), held)
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(ghosts(container)).toEqual([])
  fireEvent.mouseUp(window)

  fireEvent.mouseDown(cell(3, 0))
  fireEvent.mouseEnter(cell(4, 1), held)
  fireEvent.mouseLeave(screen.getByRole('grid'))
  expect(ghosts(container)).toEqual([])
  fireEvent.mouseUp(window)

  // Back where it began, the release's click doesn't drop the selection either.
  fireEvent.mouseDown(cell(3, 0))
  fireEvent.mouseEnter(cell(4, 1), held)
  fireEvent.mouseEnter(cell(3, 0), held)
  fireEvent.mouseUp(window)
  fireEvent.click(cell(3, 0))

  // Released outside the window, where the release isn't seen.
  fireEvent.mouseDown(cell(3, 0))
  fireEvent.mouseEnter(cell(4, 1), held)
  fireEvent.mouseEnter(cell(4, 1), { buttons: 0 })
  expect(ghosts(container)).toEqual([])

  expect(onChange).not.toHaveBeenCalled()
  expect(selectedCells()).toEqual(['(3, 0)'])
  // The next click still moves it.
  fireEvent.click(cell(4, 1))
  expect(onChange.mock.lastCall?.[0].objects).toEqual([
    { kind: 'chest', x: 4, y: 1 },
  ])
})

test('a drag begun off the selection, or with Shift, still draws a box', () => {
  const { onChange, cell } = setup(field)
  fireEvent.click(cell(3, 0))
  drag(cell, [0, 0], [2, 0])
  expect(selectedCells()).toEqual(['(0, 0)', '(1, 0)', '(2, 0)'])
  drag(cell, [2, 0], [3, 0], { shiftKey: true })
  expect(selectedCells()).toEqual(['(0, 0)', '(1, 0)', '(2, 0)', '(3, 0)'])
  expect(onChange).not.toHaveBeenCalled()
})

// Renders the editor on a map the test can put back, as App does when it undoes an edit.
function undoable(initial: GameMap) {
  const onChange = vi.fn()
  const show = (map: GameMap) => (
    <MapEditor map={map} kit="dungeon" onChange={onChange} />
  )
  const { rerender } = render(show(initial))
  const cell = (x: number, y: number) =>
    screen.getAllByRole('gridcell')[y * initial.width + x]
  return { onChange, cell, undo: () => rerender(show(initial)), show, rerender }
}

test('an undone move leaves what was selected still selected', () => {
  const { onChange, cell, undo, show, rerender } = undoable(field)
  fireEvent.click(cell(3, 0))
  drag(cell, [3, 0], [4, 1])
  rerender(show(onChange.mock.lastCall?.[0]))
  expect(selectedCells()).toEqual([])
  undo()
  expect(selectedCells()).toEqual(['(3, 0)'])

  drag(cell, [0, 0], [3, 0])
  fireEvent.click(cell(0, 1))
  rerender(show(onChange.mock.lastCall?.[0]))
  undo()
  expect(selectedCells()).toHaveLength(4)
})

test('a drag of the selection is dropped if the map changes under it', () => {
  const { onChange, cell, undo, show, rerender } = undoable(field)
  fireEvent.click(cell(3, 0))
  fireEvent.click(cell(4, 1))
  const moved = onChange.mock.lastCall?.[0]
  rerender(show(moved))
  fireEvent.click(cell(4, 1))
  fireEvent.mouseDown(cell(4, 1))
  undo()
  fireEvent.mouseEnter(cell(5, 1), held)
  fireEvent.mouseUp(window)
  expect(onChange).toHaveBeenCalledTimes(1)
})

test('Esc before the pointer leaves the cell cancels the drag', () => {
  const { onChange, cell, container } = setup(field)
  fireEvent.click(cell(3, 0))
  fireEvent.mouseDown(cell(3, 0))
  fireEvent.keyDown(window, { key: 'Escape' })
  fireEvent.mouseEnter(cell(4, 1), held)
  expect(ghosts(container)).toEqual([])
  fireEvent.mouseUp(window)
  expect(onChange).not.toHaveBeenCalled()
  expect(selectedCells()).toEqual(['(3, 0)'])
})

test('a press and release on a selected thing is still a click', () => {
  const { cell } = setup(field)
  fireEvent.click(cell(3, 0))
  fireEvent.mouseDown(cell(3, 0))
  fireEvent.mouseUp(window)
  fireEvent.click(cell(3, 0))
  expect(selectedCells()).toEqual([])
})

// Open floor with a 1x2 grave, a 3x1 table along the bottom, a chest, and a wall at the bottom
// right.
const hall: GameMap = {
  ...start,
  width: 6,
  height: 4,
  tiles: [
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 1],
  ],
  objects: [{ kind: 'chest', x: 5, y: 0 }],
  props: [
    { kind: 'grave', x: 0, y: 0 },
    { kind: 'work_table', x: 1, y: 3 },
  ],
}

test('a prop is selected, moved, dragged, and erased whole', async () => {
  vi.mocked(client.drawMap).mockResolvedValue({
    ...drawingOf(hall),
    prop_sizes: { grave: [1, 2], work_table: [3, 1] },
  })
  const { onChange, cell, tool } = setup(hall)
  // Its size comes with the kit's drawing.
  await waitFor(() =>
    expect(cell(0, 1).getAttribute('aria-label')).toBe(
      '(0, 1) · floor · grave',
    ),
  )
  fireEvent.click(cell(0, 1))
  expect(selectedCells()).toEqual(['(0, 0)', '(0, 1)'])
  // The grabbed cell lands where it is moved to.
  fireEvent.click(cell(4, 1))
  expect(onChange.mock.lastCall?.[0].props).toEqual([
    { kind: 'grave', x: 4, y: 0 },
    hall.props[1],
  ])

  fireEvent.click(cell(1, 3))
  expect(selectedCells()).toEqual(['(1, 3)', '(2, 3)', '(3, 3)'])
  // Its right end would land on the wall.
  fireEvent.click(cell(3, 3))
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't move there: (5, 3) · wall is in the way.",
  )
  expect(selectedCells()).toHaveLength(3)
  drag(cell, [2, 3], [2, 2])
  expect(onChange.mock.lastCall?.[0].props).toEqual([
    { kind: 'grave', x: 4, y: 0 },
    { kind: 'work_table', x: 1, y: 2 },
  ])

  tool('erase')
  fireEvent.click(cell(3, 2))
  expect(onChange.mock.lastCall?.[0].props).toEqual([
    { kind: 'grave', x: 4, y: 0 },
  ])
})

// A shrine of a grave and, beside its foot, a table, which the place panel lays out as one zone.
const SHRINE_CELLS: [number, number][] = [
  [0, 0],
  [0, 1],
  [1, 1],
  [2, 1],
  [3, 1],
]
function shrineLayout(width = 4, height = 2): GameMap {
  return {
    ...start,
    width,
    height,
    tiles: Array.from({ length: height }, () => Array<0>(width).fill(0)),
    objects: [],
    props: [
      { kind: 'grave', x: 0, y: 0, zone: 0 },
      { kind: 'work_table', x: 1, y: 1, zone: 0 },
    ],
    zones: [{ kind: 'shrine', cells: SHRINE_CELLS, reach: [[0, 0]] }],
  }
}
const shrine: Placeable = {
  kind: 'shrine',
  layer: 'zone',
  tiles: [1, 2, 2, 2, 1, 3, 3, 3],
  size: [4, 2],
  blocking: true,
  layout: shrineLayout(),
}

test("zones suggested for the scene list above the kit's, and draw with its recipes", async () => {
  const recipes: Recipe[] = [
    {
      name: 'forge',
      about: 'a smithy',
      size: [4, 2],
      mark: 'grave',
      pieces: [],
    },
  ]
  const forge: Placeable = {
    ...shrine,
    kind: 'forge',
    suggested: true,
    layout: {
      ...shrineLayout(),
      zones: [{ kind: 'forge', cells: SHRINE_CELLS, reach: [[0, 0]] }],
    },
  }
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => ({
    ...drawingOf(map),
    prop_sizes: { grave: [1, 2], work_table: [3, 1] },
    placeables: [forge, shrine],
  }))
  const onChange = vi.fn()
  render(
    <MapEditor
      map={{ ...hall, props: [] }}
      kit="dungeon"
      onChange={onChange}
      recipes={recipes}
    />,
  )
  await waitFor(() =>
    expect(client.drawMap).toHaveBeenCalledWith(
      'dungeon',
      expect.anything(),
      recipes,
    ),
  )
  fireEvent.click(await screen.findByRole('button', { name: 'place' }))
  const panel = screen.getByRole('dialog', { name: 'Place' })
  expect(
    within(panel)
      .getAllByRole('heading')
      .map((h) => h.textContent),
  ).toEqual(['Suggested zones · 1', 'Zones · 1'])
  // It places as any zone does.
  fireEvent.click(within(panel).getByRole('button', { name: 'forge' }))
  const cells = screen.getAllByRole('gridcell')
  // Its table would land on the wall.
  fireEvent.click(cells[2 * hall.width + 2])
  expect(onChange).not.toHaveBeenCalled()
  fireEvent.click(cells[0])
  expect(onChange.mock.lastCall?.[0].zones).toEqual([
    { kind: 'forge', cells: SHRINE_CELLS, reach: [[0, 0]] },
  ])
})

test('a zone places from the panel, and is selected, moved, erased, and ungrouped whole', async () => {
  const room = { ...hall, props: [] }
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => ({
    ...drawingOf(map),
    prop_sizes: { grave: [1, 2], work_table: [3, 1] },
    placeables: [shrine],
  }))
  const { onChange, cell, tool, container } = setup(room)
  await choose('shrine')
  expect(
    within(screen.getByRole('toolbar')).getByRole('button', { name: 'place' })
      .title,
  ).toBe('Place: shrine · 4×2')
  // Its preview shows each of its cells once, and only where the pointer is now.
  fireEvent.mouseEnter(cell(0, 0))
  fireEvent.mouseEnter(cell(1, 0))
  expect(container.querySelectorAll('.drag-ghost')).toHaveLength(
    SHRINE_CELLS.length,
  )
  // Its table would land on the wall.
  fireEvent.click(cell(2, 2))
  expect(onChange).not.toHaveBeenCalled()
  fireEvent.click(cell(0, 0))
  expect(onChange.mock.lastCall?.[0].zones).toEqual([
    { kind: 'shrine', cells: SHRINE_CELLS, reach: [[0, 0]] },
  ])
  expect(onChange.mock.lastCall?.[0].props).toEqual([
    { kind: 'grave', x: 0, y: 0, zone: 0 },
    { kind: 'work_table', x: 1, y: 1, zone: 0 },
  ])

  tool('select')
  const ungroupButton = screen.getByRole('button', { name: 'ungroup' })
  expect(ungroupButton.title).toBe('ungroup: will break the zone')
  expect(ungroupButton.hasAttribute('disabled')).toBe(true)
  fireEvent.click(cell(2, 1))
  expect(selectedCells()).toEqual([
    '(0, 0)',
    '(0, 1)',
    '(1, 1)',
    '(2, 1)',
    '(3, 1)',
  ])
  expect(cell(2, 1).getAttribute('aria-label')).toBe(
    '(2, 1) · floor · work table · in shrine',
  )
  // The grabbed cell lands where it is moved to, and the grave comes with the table.
  fireEvent.click(cell(2, 2))
  expect(onChange.mock.lastCall?.[0].props).toEqual([
    { kind: 'grave', x: 0, y: 1, zone: 0 },
    { kind: 'work_table', x: 1, y: 2, zone: 0 },
  ])
  expect(onChange.mock.lastCall?.[0].zones[0].reach).toEqual([[0, 1]])

  tool('erase')
  fireEvent.mouseEnter(cell(0, 1))
  expect(screen.getByRole('status').textContent).toContain('erase shrine 4×2')

  tool('select')
  fireEvent.click(cell(0, 2))
  expect(ungroupButton.hasAttribute('disabled')).toBe(false)
  fireEvent.click(ungroupButton)
  const loose = onChange.mock.lastCall?.[0]
  expect(loose.zones).toEqual([])
  expect(loose.props.map((p: { zone?: number | null }) => p.zone)).toEqual([
    null,
    null,
  ])
  // Each prop now goes on its own.
  tool('erase')
  fireEvent.click(cell(0, 1))
  expect(onChange.mock.lastCall?.[0].props).toEqual([
    { kind: 'work_table', x: 1, y: 2, zone: null },
  ])
})

test('a zone with sizes it may take is laid out at the size a drag gives', async () => {
  const room = { ...hall, props: [] }
  const sized = { ...shrine, smallest: [2, 2], largest: [6, 3] } as Placeable
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => ({
    ...drawingOf(map),
    prop_sizes: { grave: [1, 2], work_table: [3, 1] },
    placeables: [sized],
  }))
  const wide = shrineLayout(5, 2)
  vi.mocked(client.layoutZone).mockResolvedValue({
    ...sized,
    size: [5, 2],
    layout: {
      ...wide,
      zones: [{ ...wide.zones[0], cells: [...SHRINE_CELLS, [4, 1]] }],
    },
  })
  const { onChange, cell, container } = setup(room)
  await choose('shrine')
  fireEvent.mouseEnter(cell(0, 0))
  fireEvent.mouseDown(cell(0, 0))
  fireEvent.mouseEnter(cell(4, 1), held)
  // Its box is shown at the size dragged, before it is laid out.
  const ghosts = Array.from(container.querySelectorAll('.drag-ghost'))
  expect(
    ghosts.some((g) =>
      g.getAttribute('style')?.includes('left: 128px; top: 32px'),
    ),
  ).toBe(true)
  fireEvent.mouseUp(window)
  await waitFor(() => expect(onChange).toHaveBeenCalled())
  expect(client.layoutZone).toHaveBeenCalledWith('dungeon', 'shrine', 5, 2)
  expect(onChange.mock.lastCall?.[0].zones[0].cells).toContainEqual([4, 1])
})

test('a sized zone laid out after another edit is dropped, not stamped on the old map', async () => {
  const room = { ...hall, props: [] }
  const sized = { ...shrine, smallest: [2, 2], largest: [6, 3] } as Placeable
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => ({
    ...drawingOf(map),
    prop_sizes: { grave: [1, 2], work_table: [3, 1] },
    placeables: [sized],
  }))
  let lay: (p: Placeable) => void = () => {}
  vi.mocked(client.layoutZone).mockReturnValue(
    new Promise((resolve) => (lay = resolve)),
  )
  const { onChange, cell, tool } = setup(room)
  await choose('shrine')
  fireEvent.mouseEnter(cell(0, 0))
  fireEvent.mouseDown(cell(0, 0))
  fireEvent.mouseEnter(cell(4, 1), held)
  fireEvent.mouseUp(window)
  // The chest is erased while the shrine is laid out.
  tool('erase')
  fireEvent.mouseDown(cell(5, 0))
  fireEvent.mouseUp(window)
  expect(onChange).toHaveBeenCalledTimes(1)
  const wide = shrineLayout(5, 2)
  lay({ ...sized, size: [5, 2], layout: wide })
  await act(async () => {})
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(onChange.mock.lastCall?.[0].objects).toEqual([])
})

test("a map with props can't be edited until a drawing gives their sizes", async () => {
  let draw: (drawing: Drawing) => void = () => {}
  vi.mocked(client.drawMap).mockReturnValue(
    new Promise((resolve) => (draw = resolve)),
  )
  const { onChange, cell, tool } = setup(hall)
  // Erasing the grave.
  tool('erase')
  fireEvent.mouseDown(cell(0, 0))
  fireEvent.mouseUp(window)
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't edit yet: the kit's piece sizes haven't loaded.",
  )

  await act(async () =>
    draw({
      ...drawingOf(hall),
      prop_sizes: { grave: [1, 2], work_table: [3, 1] },
      placeables: OBJECTS,
    }),
  )
  await choose('key')
  fireEvent.click(cell(0, 1))
  expect(onChange).not.toHaveBeenCalled()
  fireEvent.click(cell(2, 1))
  expect(onChange.mock.lastCall?.[0].objects).toContainEqual({
    kind: 'key',
    x: 2,
    y: 1,
  })
})

test('a map with no props edits before any drawing', () => {
  const { onChange, cell, tool } = setup(doorless)
  tool('door')
  fireEvent.mouseDown(cell(3, 0))
  fireEvent.mouseUp(window)
  expect(onChange).toHaveBeenCalledTimes(1)
})

// What the kit can place: a guard, a house and a pen that size from 3×2 and 3×3, a sheep,
// which goes in a pen, a 1×2 grave, a sword, and weeds, which are decor.
const decorated: Drawing = {
  ...drawingOf(hall),
  prop_sizes: { grave: [1, 2], work_table: [3, 1], sword: [1, 1] },
  placeables: [
    OBJECTS[0],
    {
      kind: 'house',
      layer: 'building',
      tiles: [20, 21, 22, 32, 33, 34],
      size: [3, 2],
      blocking: true,
      smallest: [3, 2],
      largest: [4, 3],
    },
    {
      kind: 'pen',
      layer: 'building',
      tiles: [40, 41, 42, 52, 53, 54, 64, 65, 66],
      size: [3, 3],
      blocking: true,
      smallest: [3, 3],
      largest: [6, 6],
    },
    {
      kind: 'sheep',
      layer: 'animal',
      tiles: [70],
      size: [1, 1],
      blocking: false,
    },
    {
      kind: 'grave',
      layer: 'prop',
      tiles: [1, 13],
      size: [1, 2],
      blocking: true,
      group: 'object',
    },
    {
      kind: 'sword',
      layer: 'prop',
      tiles: [2],
      size: [1, 1],
      blocking: false,
      group: 'item',
    },
    {
      kind: 'weeds',
      layer: 'decor',
      tiles: [3],
      size: [1, 1],
      blocking: false,
      group: 'decor',
    },
  ],
}

test('the place panel groups everything the kit can place and searches it by name', async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  setup(hall)
  // No per-object buttons: objects are placed from the panel.
  expect(screen.queryByRole('button', { name: 'enemy' })).toBeNull()
  fireEvent.click(await screen.findByRole('button', { name: 'place' }))
  const panel = screen.getByRole('dialog', { name: 'Place' })
  const headings = () =>
    within(panel)
      .queryAllByRole('heading')
      .map((h) => h.textContent)
  // No title.
  expect(headings()).toEqual([
    'Gameplay · 1',
    'Buildings · 2',
    'Animals · 1',
    'Scenery · 1',
    'Items · 1',
    'Ground details · 1',
  ])
  expect(within(panel).getByRole('button', { name: 'grave' }).textContent).toBe(
    'grave1×2',
  )
  const search = within(panel).getByRole('searchbox')
  expect(search.getAttribute('placeholder')).toBe('Search…')
  fireEvent.change(search, { target: { value: 'e' } })
  expect(headings()).toEqual([
    'Gameplay · 1',
    'Buildings · 2',
    'Animals · 1',
    'Scenery · 1',
    'Ground details · 1',
  ])
  fireEvent.change(search, { target: { value: 'SWO' } })
  expect(
    within(panel)
      .getAllByRole('button')
      .map((b) => b.getAttribute('aria-label')),
  ).toEqual(['sword'])
  fireEvent.change(search, { target: { value: 'moon' } })
  expect(within(panel).getByText('No matches.')).toBeTruthy()
  // Esc closes it.
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).toBeNull()
})

// Two pens side by side, each with a yard of 2 x 2, and a sheep in the first.
const farmyard: GameMap = {
  ...start,
  width: 9,
  height: 4,
  tiles: Array.from({ length: 4 }, () => Array<0>(9).fill(0)),
  objects: [],
  buildings: [
    { kind: 'pen', x: 0, y: 0, width: 4, height: 4, door: 1 },
    { kind: 'pen', x: 5, y: 0, width: 4, height: 4, door: 1 },
  ],
  animals: [{ kind: 'sheep', x: 1, y: 1 }],
}

test('an animal places in a pen, and is selected, moved, and erased alone', async () => {
  const animals = decorated.placeables!.filter((p) => p.layer === 'animal')
  vi.mocked(client.drawMap).mockResolvedValue({
    ...drawingOf(farmyard),
    placeables: animals,
  })
  const { onChange, cell, container } = setup(farmyard)
  const herds = () => onChange.mock.lastCall?.[0].animals
  const blocked = () => container.querySelectorAll('.drag-ghost.blocked')

  // On a fence, or on the sheep, the preview is red and a click places nothing, saying what
  // is in the way.
  await choose('sheep')
  fireEvent.mouseEnter(cell(0, 1))
  expect(blocked()).toHaveLength(1)
  fireEvent.click(cell(0, 1))
  fireEvent.mouseEnter(cell(1, 1))
  expect(blocked()).toHaveLength(1)
  fireEvent.click(cell(1, 1))
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByRole('alert').textContent).toContain(
    "Can't place there: (1, 1) · floor · pen · sheep is in the way.",
  )
  // Outside the pens it places too.
  fireEvent.mouseEnter(cell(4, 2))
  expect(blocked()).toHaveLength(0)
  fireEvent.click(cell(4, 2))
  expect(herds()).toEqual([
    { kind: 'sheep', x: 1, y: 1 },
    { kind: 'sheep', x: 4, y: 2 },
  ])

  // A click selects the sheep, not its pen, and a click on a free cell moves it there.
  fireEvent.click(screen.getByRole('button', { name: 'select' }))
  fireEvent.click(cell(1, 1))
  expect(cell(1, 1).getAttribute('aria-selected')).toBe('true')
  expect(cell(0, 0).getAttribute('aria-selected')).toBe('false')
  expect(cell(1, 1).getAttribute('aria-label')).toBe(
    '(1, 1) · floor · pen · sheep',
  )
  fireEvent.click(cell(7, 1))
  expect(herds()).toEqual([
    { kind: 'sheep', x: 7, y: 1 },
    { kind: 'sheep', x: 4, y: 2 },
  ])

  fireEvent.click(screen.getByRole('button', { name: 'erase' }))
  fireEvent.click(cell(7, 1))
  expect(herds()).toEqual([{ kind: 'sheep', x: 4, y: 2 }])
})

test('places the chosen decoration where it fits, previewing the cells it covers', async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  const { onChange, cell, container } = setup(hall)
  await choose('grave')
  expect(screen.queryByRole('dialog')).toBeNull()
  const button = screen.getByRole('button', { name: 'place' })
  expect(button.getAttribute('aria-pressed')).toBe('true')

  fireEvent.mouseEnter(cell(2, 0))
  expect(screen.getByRole('status').textContent).toContain(
    '(2, 0) · floor · place grave · 1×2',
  )
  expect(container.querySelectorAll('.drag-ghost')).toHaveLength(2)
  expect(container.querySelectorAll('.drag-ghost.blocked')).toHaveLength(0)
  fireEvent.click(cell(2, 0))
  expect(onChange.mock.lastCall?.[0].props).toEqual([
    ...hall.props,
    { kind: 'grave', x: 2, y: 0 },
  ])

  // Its lower cell would be on the wall.
  fireEvent.mouseEnter(cell(5, 2))
  expect(container.querySelectorAll('.drag-ghost.blocked')).toHaveLength(2)
  fireEvent.click(cell(5, 2))
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't place there: (5, 3) · wall is in the way.",
  )

  // A press on the map that closes the panel places nothing.
  fireEvent.click(screen.getByRole('button', { name: 'place' }))
  fireEvent.mouseDown(cell(3, 1))
  fireEvent.mouseUp(cell(3, 1))
  fireEvent.click(cell(3, 1))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(onChange).toHaveBeenCalledTimes(1)
  await new Promise((done) => setTimeout(done))

  await choose('weeds')
  fireEvent.click(cell(4, 1))
  expect(onChange.mock.lastCall?.[0].decor).toEqual([
    { kind: 'weeds', x: 4, y: 1 },
  ])
  // Back to select, nothing is previewed.
  fireEvent.click(screen.getByRole('button', { name: 'select' }))
  fireEvent.mouseEnter(cell(3, 1))
  expect(container.querySelectorAll('.drag-ghost')).toHaveLength(0)
})

test('a house or pen places at its size by click, and at the size dragged, within its limits', async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  const { onChange, cell, container } = setup(hall)
  const ghosts = () => container.querySelectorAll('.drag-ghost')
  const blocked = () => container.querySelectorAll('.drag-ghost.blocked')
  const added = () => onChange.mock.lastCall?.[0].buildings.at(-1)

  // A click places a house at its default size, its door in the middle of its bottom row.
  await choose('house')
  fireEvent.mouseEnter(cell(1, 0))
  expect(screen.getByRole('status').textContent).toContain(
    'place house · drag to resize',
  )
  expect([ghosts().length, blocked().length]).toEqual([6, 0])
  expect(container.querySelector('.place-sprite')).not.toBeNull()
  fireEvent.mouseDown(cell(1, 0))
  fireEvent.mouseUp(window)
  fireEvent.click(cell(1, 0))
  expect(added()).toEqual({
    kind: 'house',
    x: 1,
    y: 0,
    width: 3,
    height: 2,
    door: 1,
  })
})

test('a drag sizes a house or pen to the box it spans, clamped to its limits', async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  const { onChange, cell, container } = setup(hall)
  const ghosts = () => container.querySelectorAll('.drag-ghost')
  const added = () => onChange.mock.lastCall?.[0].buildings.at(-1)

  // A pen dragged over 4×3 cells. Its sprite is drawn at its default size only.
  await choose('pen')
  fireEvent.mouseEnter(cell(1, 0))
  fireEvent.mouseDown(cell(1, 0))
  fireEvent.mouseEnter(cell(4, 2), held)
  expect(ghosts()).toHaveLength(12)
  expect(container.querySelector('.place-sprite')).toBeNull()
  fireEvent.mouseUp(window)
  expect(added()).toEqual({
    kind: 'pen',
    x: 1,
    y: 0,
    width: 4,
    height: 3,
    door: 2,
  })
})

test('a house dragged up and left grows that way, no wider or shorter than it can be', async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  const { onChange, cell } = setup(hall)
  await choose('house')
  // Five cells across and one down: four wide, its largest, and two high, its smallest.
  fireEvent.mouseEnter(cell(4, 1))
  fireEvent.mouseDown(cell(4, 1))
  fireEvent.mouseEnter(cell(0, 1), held)
  fireEvent.mouseUp(window)
  expect(onChange.mock.lastCall?.[0].buildings).toEqual([
    { kind: 'house', x: 1, y: 1, width: 4, height: 2, door: 2 },
  ])
})

test('Esc drops a drag that sizes a building', async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  const { onChange, cell } = setup(hall)
  await choose('pen')
  fireEvent.mouseEnter(cell(1, 0))
  fireEvent.mouseDown(cell(1, 0))
  fireEvent.mouseEnter(cell(4, 2), held)
  fireEvent.keyDown(window, { key: 'Escape' })
  fireEvent.mouseUp(window)
  expect(onChange).not.toHaveBeenCalled()
  // The next click places again.
  fireEvent.mouseDown(cell(1, 0))
  fireEvent.mouseUp(window)
  fireEvent.click(cell(1, 0))
  expect(onChange).toHaveBeenCalledTimes(1)
})

test('a right click drops a drag that sizes a building', async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  const { onChange, cell } = setup(hall)
  await choose('pen')
  fireEvent.mouseEnter(cell(1, 0))
  fireEvent.mouseDown(cell(1, 0))
  fireEvent.mouseEnter(cell(4, 2), held)
  fireEvent.mouseDown(cell(4, 2), { button: 2, buttons: 3 })
  fireEvent.mouseUp(window, { button: 2 })
  fireEvent.contextMenu(cell(4, 2))
  fireEvent.mouseUp(window)
  fireEvent.click(cell(4, 2))
  expect(onChange).not.toHaveBeenCalled()
  expect(
    screen.getByRole('button', { name: 'select' }).getAttribute('aria-pressed'),
  ).toBe('true')
})

test('a drag that sizes a building ends where its release went unseen', async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  const { onChange, cell } = setup(hall)
  await choose('pen')
  fireEvent.mouseEnter(cell(1, 0))
  fireEvent.mouseDown(cell(1, 0))
  fireEvent.mouseEnter(cell(4, 2), held)
  // Back with no button held: it was let go outside the window.
  fireEvent.mouseEnter(cell(4, 3))
  fireEvent.mouseUp(window)
  expect(onChange).not.toHaveBeenCalled()
})

test("a building isn't placed where it would cover a piece or a wall", async () => {
  vi.mocked(client.drawMap).mockResolvedValue(decorated)
  const { onChange, cell, container } = setup(hall)
  await choose('pen')
  // Its bottom row would cover the work table and the wall.
  fireEvent.mouseEnter(cell(2, 1))
  expect(container.querySelectorAll('.drag-ghost.blocked')).toHaveLength(9)
  fireEvent.mouseDown(cell(2, 1))
  fireEvent.mouseUp(window)
  fireEvent.click(cell(2, 1))
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByRole('alert').textContent).toBe(
    "Can't place there: (2, 3) · floor · work table is in the way.",
  )
})

test('a notice goes away on its own, and the same notice again shows it for longer', async () => {
  const { cell, tool } = setup()
  tool('door')
  vi.useFakeTimers()
  const notice = () => screen.queryByRole('alert')
  fireEvent.click(cell(1, 1))
  expect(notice()).not.toBeNull()
  act(() => vi.advanceTimersByTime(NOTICE_MS - 1))
  fireEvent.click(cell(1, 1))
  act(() => vi.advanceTimersByTime(NOTICE_MS - 1))
  expect(notice()).not.toBeNull()
  act(() => vi.advanceTimersByTime(1))
  expect(notice()).toBeNull()
})

test('a typed zoom percent goes to the nearest whole-pixel cell size, within the limits', () => {
  const { onChange } = setup(doorless)
  // Typed, and Enter or leaving the field zooms to it.
  const type = (text: string, end: 'Enter' | 'blur' = 'Enter') => {
    fireEvent.focus(zoomField())
    fireEvent.change(zoomField(), { target: { value: text } })
    if (end === 'Enter') fireEvent.keyDown(zoomField(), { key: 'Enter' })
    else fireEvent.blur(zoomField())
  }
  type('75')
  expect([cellSize(), zoomLevel()]).toEqual(['24px', '75%'])
  // 51% is 16.32px, so it shows the 16px it can draw.
  type('51.4%', 'blur')
  expect([cellSize(), zoomLevel()]).toEqual(['16px', '50%'])
  type('1000')
  expect([cellSize(), zoomLevel()]).toEqual(['64px', '200%'])
  type('0')
  expect([cellSize(), zoomLevel()]).toEqual(['4px', '13%'])

  // Anything but a number, and Esc, put back the zoom.
  type('big')
  expect([cellSize(), zoomLevel()]).toEqual(['4px', '13%'])
  fireEvent.change(zoomField(), { target: { value: '90' } })
  fireEvent.keyDown(zoomField(), { key: 'Escape' })
  expect(zoomLevel()).toBe('13%')
  fireEvent.blur(zoomField())
  expect([cellSize(), zoomLevel()]).toEqual(['4px', '13%'])

  // A press on the map, which keeps focus where it is, applies what is typed, and only that.
  fireEvent.click(screen.getByRole('button', { name: 'door' }))
  zoomField().focus()
  fireEvent.change(zoomField(), { target: { value: '50' } })
  // A wall on a straight run of the edge, where a door can go.
  const door = () => screen.getAllByRole('gridcell')[3]
  fireEvent.mouseDown(door())
  fireEvent.mouseUp(window)
  fireEvent.click(door())
  expect([cellSize(), zoomLevel()]).toEqual(['16px', '50%'])
  expect(onChange).not.toHaveBeenCalled()
  // One that leaves the zoom as it is doesn't hold the press back.
  zoomField().focus()
  fireEvent.change(zoomField(), { target: { value: '50' } })
  fireEvent.mouseUp(window)
  fireEvent.click(door())
  expect(onChange).toHaveBeenCalled()
  for (let i = 0; i < 4; i++)
    fireEvent.click(screen.getByRole('button', { name: 'Zoom out' }))
  expect(zoomLevel()).toBe('13%')

  // The buttons keep the field in step.
  fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }))
  expect(zoomLevel()).toBe('19%')
})

test('place panel lists object variants as Enemy Cyclops / NPC Wizard and places the chosen variant', async () => {
  const onChange = vi.fn()
  const onObjectKinds = vi.fn()
  const variantPlaceables: Placeable[] = [
    {
      kind: 'player_spawn',
      layer: 'object',
      tiles: [85],
      size: [1, 1],
      blocking: false,
    },
    {
      kind: 'enemy',
      layer: 'object',
      tiles: [111],
      size: [1, 1],
      blocking: false,
      variant: 'hooded_bandit',
    },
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
  ]
  const room: GameMap = {
    ...start,
    width: 5,
    height: 4,
    objects: [],
    tiles: [
      [1, 1, 2, 1, 1],
      [1, 0, 0, 0, 1],
      [1, 0, 0, 0, 1],
      [1, 1, 1, 1, 1],
    ],
  }
  stubCanvas(null)
  vi.mocked(client.drawMap).mockResolvedValue({
    ...drawingOf(room),
    placeables: variantPlaceables,
  })
  render(
    <MapEditor
      map={room}
      kit="dungeon"
      onChange={onChange}
      onObjectKinds={onObjectKinds}
    />,
  )
  await waitFor(() =>
    expect(onObjectKinds).toHaveBeenCalledWith([
      'player_spawn',
      'enemy',
      'npc',
    ]),
  )
  fireEvent.click(screen.getByRole('button', { name: 'place' }))
  expect(screen.getByRole('button', { name: 'Enemy Cyclops' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'NPC Wizard' })).toBeTruthy()
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search' }), {
    target: { value: 'cyclops' },
  })
  expect(screen.queryByRole('button', { name: 'NPC Wizard' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Enemy Cyclops' }))
  fireEvent.click(screen.getByRole('gridcell', { name: /^\(2, 1\)/ }))
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(onChange.mock.lastCall?.[0].objects).toContainEqual({
    kind: 'enemy',
    x: 2,
    y: 1,
    variant: 'cyclops',
  })
})

test('a loose object moved into a zone can be selected and moved back out without ungrouping', async () => {
  const room: GameMap = {
    ...start,
    width: 6,
    height: 4,
    tiles: [
      [1, 1, 2, 1, 1, 1],
      [1, 0, 0, 0, 0, 1],
      [1, 0, 0, 0, 0, 1],
      [1, 1, 1, 1, 1, 1],
    ],
    objects: [{ kind: 'enemy', x: 4, y: 1, variant: 'cyclops' }],
    props: [{ kind: 'grave', x: 1, y: 1, zone: 0 }],
    zones: [
      {
        kind: 'shrine',
        cells: [
          [1, 1],
          [2, 1],
          [1, 2],
          [2, 2],
        ],
        reach: [[2, 1]],
      },
    ],
  }
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const { cell, onChange } = setup(room)
  await waitFor(() => expect(client.drawMap).toHaveBeenCalled())
  // Move the loose enemy into the zone cell (2, 1).
  fireEvent.click(cell(4, 1))
  fireEvent.click(cell(2, 1))
  expect(onChange.mock.lastCall?.[0].objects).toEqual([
    { kind: 'enemy', x: 2, y: 1, variant: 'cyclops' },
  ])
  // Click the enemy inside the zone and move it right back out to (4, 2).
  fireEvent.click(cell(2, 1))
  fireEvent.click(cell(4, 2))
  const after = onChange.mock.lastCall?.[0]
  expect(after.objects).toEqual([
    { kind: 'enemy', x: 4, y: 2, variant: 'cyclops' },
  ])
  expect(after.zones).toEqual(room.zones)
  expect(after.props).toEqual(room.props)
})

test('a loose crop inside a zone can be clicked and moved out', async () => {
  const room: GameMap = {
    ...start,
    width: 6,
    height: 4,
    tiles: [
      [1, 1, 2, 1, 1, 1],
      [1, 0, 0, 0, 0, 1],
      [1, 0, 0, 0, 0, 1],
      [1, 1, 1, 1, 1, 1],
    ],
    crops: [{ plant: 'corn', stage: 1, x: 2, y: 1 }],
    props: [{ kind: 'grave', x: 1, y: 1, zone: 0 }],
    zones: [
      {
        kind: 'shrine',
        cells: [
          [1, 1],
          [2, 1],
          [1, 2],
          [2, 2],
        ],
        reach: [[2, 1]],
      },
    ],
  }
  vi.mocked(client.drawMap).mockImplementation(async (_, map) => drawingOf(map))
  const { cell, onChange } = setup(room)
  await waitFor(() => expect(client.drawMap).toHaveBeenCalled())
  fireEvent.click(cell(2, 1))
  fireEvent.click(cell(4, 2))
  const after = onChange.mock.lastCall?.[0]
  expect(after.crops).toEqual([{ plant: 'corn', stage: 1, x: 4, y: 2 }])
  expect(after.zones).toEqual(room.zones)
})

test('Grow, Shrink, and Door buttons explain how to use them in title while keeping short aria-labels', () => {
  setup()
  const toolbar = screen.getByRole('toolbar', { name: 'Tools' })
  const grow = within(toolbar).getByRole('button', { name: 'grow' })
  const shrink = within(toolbar).getByRole('button', { name: 'shrink' })
  const door = within(toolbar).getByRole('button', { name: 'door' })
  expect(grow.getAttribute('aria-label')).toBe('grow')
  expect(shrink.getAttribute('aria-label')).toBe('shrink')
  expect(door.getAttribute('aria-label')).toBe('door')
  expect(grow.title).toBe('Grow - drag to expand map')
  expect(shrink.title).toBe('Shrink - drag to shrink map')
  expect(door.title).toBe('Door - install on wall')
})

test('sizable Place pieces explain their range in tooltips and show live size in the status line during a drag', async () => {
  const sizedShrine = {
    ...shrine,
    smallest: [2, 2],
    largest: [6, 3],
  } as Placeable
  vi.mocked(client.drawMap).mockResolvedValue({
    ...decorated,
    placeables: [...decorated.placeables, sizedShrine],
  })
  const { cell } = setup(hall)
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'place' })).toBeTruthy(),
  )
  fireEvent.click(screen.getByRole('button', { name: 'place' }))
  const panel = screen.getByRole('dialog', { name: 'Place' })
  const houseBtn = within(panel).getByRole('button', { name: 'house' })
  const shrineBtn = within(panel).getByRole('button', { name: 'shrine' })
  const graveBtn = within(panel).getByRole('button', { name: 'grave' })
  expect(houseBtn.getAttribute('aria-label')).toBe('house')
  expect(houseBtn.title).toBe('house · drag to resize (3×2-4×3)')
  expect(shrineBtn.title).toBe('shrine · drag to resize (2×2-6×3)')
  // Fixed-size piece tooltip shows its size without a resize hint.
  expect(graveBtn.title).toBe('grave · 1×2')

  // Choosing a sizable piece updates the Place trigger tooltip and status line.
  fireEvent.click(houseBtn)
  expect(
    within(screen.getByRole('toolbar')).getByRole('button', { name: 'place' })
      .title,
  ).toBe('Place: house · drag to resize (3×2-4×3)')

  const status = () => screen.getByRole('status').textContent
  fireEvent.mouseEnter(cell(1, 0))
  expect(status()).toContain('place house · drag to resize')

  // Pressing on the starting cell without dragging yet still shows the hover hint.
  fireEvent.mouseDown(cell(1, 0), { button: 0 })
  expect(status()).toContain('place house · drag to resize')
  // Dragging across cells shows the live clamped size in the status line.
  fireEvent.mouseEnter(cell(5, 2), { buttons: 1 })
  expect(status()).toContain('place house · 4×3 · Esc to cancel')

  // Pressing Esc cancels the drag and restores the hover hint.
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(status()).toContain('place house · drag to resize')
})

test('Door preview shows red for existing doors and unreachable walls, and blue for valid inner-corner runs', async () => {
  const organic: GameMap = {
    ...start,
    width: 9,
    height: 7,
    objects: [
      { kind: 'player_spawn', x: 1, y: 4 },
      { kind: 'chest', x: 2, y: 1 },
    ],
    tiles: [
      [1, 1, 1, 1, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 3, 3, 3, 3],
      [1, 0, 0, 0, 1, 1, 1, 1, 1],
      [1, 0, 0, 0, 0, 0, 0, 0, 1],
      [1, 0, 0, 0, 0, 0, 0, 0, 1],
      [1, 1, 1, 2, 1, 1, 1, 1, 1],
    ],
  }
  vi.mocked(client.drawMap).mockResolvedValue({
    ...drawingOf(organic),
    shift: 0,
    placeables: [
      ...OBJECTS,
      {
        kind: 'chest',
        layer: 'object',
        tiles: [86],
        size: [1, 1],
        blocking: true,
      },
    ],
  })
  const { onChange, cell, tool, container } = setup(organic)
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'place' })).toBeTruthy(),
  )
  const blocked = () => container.querySelectorAll('.drag-ghost.blocked')
  const status = () => screen.getByRole('status').textContent

  tool('door')
  // Chest directly inside (2, 1) blocks top wall (2, 0) -> red preview & blocked click.
  fireEvent.mouseEnter(cell(2, 0))
  expect(blocked()).toHaveLength(1)
  expect(status()).toContain("the player can't reach it")
  fireEvent.click(cell(2, 0))
  expect(onChange).not.toHaveBeenCalled()

  // Existing door at (3, 6) -> red preview & blocked click.
  fireEvent.mouseEnter(cell(3, 6))
  expect(blocked()).toHaveLength(1)
  expect(status()).toContain("there's already a door here")
  fireEvent.click(cell(3, 6))
  expect(onChange).not.toHaveBeenCalled()

  // Straight top wall (6, 3) next to inner corner (4, 3) -> blue preview & places door.
  fireEvent.mouseEnter(cell(6, 3))
  expect(blocked()).toHaveLength(0)
  expect(status()).toContain('(6, 3) · wall · paint door')
  fireEvent.click(cell(6, 3))
  expect(onChange).toHaveBeenCalledTimes(1)
  expect(onChange.mock.lastCall?.[0].tiles[3][6]).toBe(2)
})
