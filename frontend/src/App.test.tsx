import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App, { TOAST_MS } from './App'
import * as client from './api/client'
import type { ValidationResult } from './api/client'

vi.mock('./api/client')

const SPEC: client.MapSpec = {
  theme: 'dungeon',
  mood: 'quiet',
  kit: 'dungeon',
  width: 4,
  height: 4,
  shape: 'rect',
  boundary: 'wall',
  decor: 'none',
  zones: [],
  doors: 1,
  objects: [],
  rules: [],
  recipes: [],
}

beforeEach(() => {
  vi.resetAllMocks()
  // App saves its work here, so each test starts from an empty session.
  localStorage.clear()
  // The editor falls back to colored cells, which these tests read.
  vi.mocked(client.drawMap).mockRejectedValue(new Error('no drawing in tests'))
  // No LLM in tests, so no zones are suggested.
  vi.mocked(client.suggestRecipes).mockResolvedValue([])
  // One turn settles every field, so Generate map unlocks after the first idea.
  vi.mocked(client.interview).mockResolvedValue({
    type: 'done',
    message: 'The spec is ready.',
    question: null,
    draft: SPEC,
    spec: SPEC,
  })
  vi.mocked(client.generate).mockResolvedValue({
    map: {
      width: 4,
      height: 4,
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
        [1, 0, 0, 1],
        [1, 1, 1, 1],
      ],
      objects: [],
    },
    violations: [],
    explanations: [],
  })
})

// Undoes the download stubs below after every test, even a failed one.
const realUrl = {
  createObjectURL: URL.createObjectURL,
  revokeObjectURL: URL.revokeObjectURL,
}
afterEach(() => {
  Object.assign(URL, realUrl)
  vi.restoreAllMocks()
})

// A promise the test settles by hand, to control the order replies arrive in.
function later<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

const issues = (text: string): ValidationResult => ({
  violations: [],
  explanations: [{ code: 'door_count', text }],
})

// Sends an idea, makes a map from the spec, and waits for the map's cells.
async function generateMap() {
  render(<App />)
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'room' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await screen.findByText('The spec is ready.')
  fireEvent.click(screen.getByRole('button', { name: 'Generate map' }))
  return screen.findAllByRole('gridcell')
}

// Starts over, and says yes when asked.
function startOver() {
  fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
  const dialog = screen.getByRole('alertdialog', { name: 'Start over?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Start over' }))
}

// Goes back to the interview and asks for a new map from the same spec.
function regenerate() {
  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  fireEvent.click(screen.getByRole('button', { name: 'Generate map' }))
}

// Makes a new map from the same spec in place of the one on screen, once asked.
function replaceMap() {
  regenerate()
  fireEvent.click(screen.getByRole('button', { name: 'Replace map' }))
}

test('an idea becomes a map with its issues', async () => {
  await generateMap()
  screen.getByText('No issues found.')
  expect(client.generate).toHaveBeenCalledWith(SPEC, expect.any(Number))
  // The editor asks for the map drawn with the spec's kit, once its effect has run.
  await waitFor(() =>
    expect(client.drawMap).toHaveBeenCalledWith(
      SPEC.kit,
      expect.anything(),
      [],
    ),
  )
})

const FORGE: client.Recipe = {
  name: 'forge',
  about: 'a smithy',
  size: [5, 4],
  mark: 'anvil',
  pieces: [],
}

test('zones suggested for the scene are kept with its spec, and the editor offers them', async () => {
  vi.mocked(client.suggestRecipes).mockResolvedValue([FORGE])
  await generateMap()
  expect(client.suggestRecipes).toHaveBeenCalledWith(SPEC)
  await waitFor(() =>
    expect(client.drawMap).toHaveBeenLastCalledWith(
      SPEC.kit,
      expect.anything(),
      [FORGE],
    ),
  )
  // A new map of the same scene keeps them, without asking again.
  replaceMap()
  await waitFor(() => expect(client.generate).toHaveBeenCalledTimes(2))
  expect(client.generate).toHaveBeenLastCalledWith(
    { ...SPEC, recipes: [FORGE] },
    expect.any(Number),
  )
  expect(client.suggestRecipes).toHaveBeenCalledTimes(1)
})

test("a failed suggestion leaves the editor the kit's zones alone", async () => {
  vi.mocked(client.suggestRecipes).mockRejectedValue(new Error('no LLM'))
  await generateMap()
  await waitFor(() =>
    expect(client.drawMap).toHaveBeenCalledWith(
      SPEC.kit,
      expect.anything(),
      [],
    ),
  )
  expect(screen.queryByRole('alert')).toBeNull()
})

test('regenerating the same scene while suggestions are in flight still keeps them', async () => {
  const first = later<client.Recipe[]>()
  const second = later<client.Recipe[]>()
  vi.mocked(client.suggestRecipes)
    .mockReturnValueOnce(first.promise)
    .mockReturnValueOnce(second.promise)
  await generateMap()
  // Regenerate before the first /api/recipes reply lands.
  replaceMap()
  await waitFor(() => expect(client.generate).toHaveBeenCalledTimes(2))
  await act(async () => first.resolve([FORGE]))
  await waitFor(() =>
    expect(client.drawMap).toHaveBeenLastCalledWith(
      SPEC.kit,
      expect.anything(),
      [FORGE],
    ),
  )
})

test('reloading a session saved with empty recipes fetches suggested zones again', async () => {
  vi.mocked(client.suggestRecipes)
    .mockResolvedValueOnce([])
    .mockResolvedValueOnce([FORGE])
  await generateMap()
  reload()
  await waitFor(() =>
    expect(client.drawMap).toHaveBeenLastCalledWith(
      SPEC.kit,
      expect.anything(),
      [FORGE],
    ),
  )
})

test('going back to the interview keeps the chat', async () => {
  await generateMap()
  // Hidden on the editor, but kept.
  expect(screen.queryByRole('log')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  expect(screen.getByRole('log').textContent).toContain('The spec is ready.')
  fireEvent.click(screen.getByRole('button', { name: '2 · Edit' }))
  screen.getAllByRole('gridcell')
})

test('start over clears the map and the chat', async () => {
  await generateMap()
  startOver()
  expect(screen.queryAllByRole('gridcell')).toHaveLength(0)
  expect(screen.queryByText('The spec is ready.')).toBeNull()
  expect(screen.getByRole('button', { name: '2 · Edit' })).toHaveProperty(
    'disabled',
    true,
  )
})

test('a map that arrives after start over is dropped', async () => {
  render(<App />)
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'room' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await screen.findByText('The spec is ready.')
  const pending = later<client.GenerateResult>()
  vi.mocked(client.generate).mockReturnValueOnce(pending.promise)
  fireEvent.click(screen.getByRole('button', { name: 'Generate map' }))
  startOver()
  await act(async () =>
    pending.resolve({
      map: {
        width: 1,
        height: 1,
        tiles: [[1]],
        objects: [],
        boundary: 'wall',
        buildings: [],
        animals: [],
        crops: [],
        decor: [],
        props: [],
        zones: [],
      },
      violations: [],
      explanations: [],
    }),
  )
  expect(screen.queryAllByRole('gridcell')).toHaveLength(0)
  screen.getByLabelText('Message')
})

test('a new, smaller map starts the editor fresh', async () => {
  const cells = await generateMap()
  fireEvent.mouseEnter(cells[15]) // (3, 3), which the next map doesn't have.
  vi.mocked(client.generate).mockResolvedValue({
    map: {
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
      objects: [],
    },
    violations: [],
    explanations: [],
  })
  replaceMap()
  await waitFor(() => expect(screen.getAllByRole('gridcell')).toHaveLength(9))
  expect(screen.getByRole('status').textContent).toContain('Hover a cell')
})

test('each edit runs validation', async () => {
  vi.mocked(client.validate).mockResolvedValue({
    violations: [],
    explanations: [{ code: 'door_count', text: 'Wrong number of doors.' }],
  })
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'erase' }))
  fireEvent.click(cells[1]) // The door at (1, 0), which closes to wall.
  await screen.findByText('Wrong number of doors.')
  const [, map] = vi.mocked(client.validate).mock.lastCall!
  expect(map.tiles[0]).toEqual([1, 1, 1, 1])
})

test('an edit made while the last one is checked is ignored', async () => {
  const first = later<ValidationResult>()
  vi.mocked(client.validate)
    .mockReturnValueOnce(first.promise)
    .mockResolvedValueOnce(issues('Second.'))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  fireEvent.click(cells[10]) // Ignored: the first edit is still being checked.
  expect(client.validate).toHaveBeenCalledTimes(1)
  expect(cells[10].getAttribute('aria-label')).toBe('(2, 2) · floor')

  await act(async () => first.resolve(issues('First.')))
  fireEvent.click(cells[10])
  await screen.findByText('Second.')
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · wall')
  expect(cells[10].getAttribute('aria-label')).toBe('(2, 2) · wall')
})

// A check that finds the door at (1, 0) cut off, as a hard rule or not.
const blocked = (blocking: boolean): ValidationResult => ({
  violations: [{ code: 'door_unreachable', x: 1, y: 0, details: {}, blocking }],
  explanations: [
    { code: 'door_unreachable', text: "The door at (1, 0) can't be reached." },
  ],
})

test('an edit that breaks a hard rule is undone, and the toast says why', async () => {
  vi.mocked(client.validate)
    .mockResolvedValueOnce(blocked(true))
    .mockResolvedValueOnce(issues('Fine.'))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  const toast = await screen.findByRole('alert')
  expect(toast.textContent).toBe(
    "Edit undone. The door at (1, 0) can't be reached.",
  )
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · floor')
  // The issues are still the map's own, not the undone edit's.
  screen.getByText('No issues found.')

  fireEvent.click(cells[10]) // The next edit clears the toast.
  await screen.findByText('Fine.')
  expect(screen.queryByRole('alert')).toBeNull()
  expect(cells[10].getAttribute('aria-label')).toBe('(2, 2) · wall')
})

test('a spec-rule issue does not undo the edit', async () => {
  vi.mocked(client.validate).mockResolvedValue(blocked(false))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByText("The door at (1, 0) can't be reached.")
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · wall')
  expect(screen.queryByRole('alert')).toBeNull()
})

test('a hard-rule problem the map already had does not block edits', async () => {
  const missing = (found: number): client.Violation => ({
    code: 'missing_object',
    details: { kind: 'chest', expected: 2, found },
    blocking: true,
  })
  const text = (found: number) => ({
    code: 'missing_object',
    text: `Too few chests: ${found}.`,
  })
  vi.mocked(client.generate).mockResolvedValue({
    ...(await client.generate(SPEC, 0)),
    violations: [missing(1)],
    explanations: [text(1)],
  })
  // The edit leaves fewer chests, but it's the same problem, so the edit stays.
  vi.mocked(client.validate).mockResolvedValue({
    violations: [missing(0)],
    explanations: [text(0)],
  })
  const cells = await generateMap()
  screen.getByText('Too few chests: 1.')
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByText('Too few chests: 0.')
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · wall')
  expect(screen.queryByRole('alert')).toBeNull()
})

test('a click before an undo is drawn does not build on the undone edit', async () => {
  const check = later<ValidationResult>()
  vi.mocked(client.validate)
    .mockReturnValueOnce(check.promise)
    .mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  // The check comes back outside act, so React hasn't drawn the undo yet when the user
  // clicks again. That click still sees the edit as being checked, and is ignored. (With
  // `checking` as a ref, cleared before the redraw, this test fails.)
  vi.spyOn(console, 'error').mockImplementation(() => {}) // React's act warning.
  check.resolve(blocked(true))
  for (let i = 0; i < 5; i++) await Promise.resolve() // The reply lands; no render yet.
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · wall')
  fireEvent.click(cells[10])
  await waitFor(() =>
    expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · floor'),
  )
  expect(cells[10].getAttribute('aria-label')).toBe('(2, 2) · floor')
  expect(client.validate).toHaveBeenCalledTimes(1)
})

test('export waits until the last edit is checked', async () => {
  const check = later<ValidationResult>()
  vi.mocked(client.validate).mockReturnValueOnce(check.promise)
  const cells = await generateMap()
  const exportButton = screen.getByRole('button', { name: 'Export for Tiled' })
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  // The edit may still be undone, so it can't be exported yet.
  expect(exportButton).toHaveProperty('disabled', true)
  await act(async () => check.resolve(blocked(true)))
  expect(exportButton).toHaveProperty('disabled', false)
})

test('an edit that cannot be checked is undone', async () => {
  vi.mocked(client.validate).mockRejectedValueOnce(new Error('backend down'))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toBe(
    "Edit undone, since it couldn't be checked. Error: backend down",
  )
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · floor')
})

test('a reply for the old map does not land on a new map', async () => {
  const old = later<ValidationResult>()
  vi.mocked(client.validate).mockReturnValueOnce(old.promise)
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  vi.mocked(client.generate).mockResolvedValue({
    ...(await vi.mocked(client.generate).mock.results[0].value),
    explanations: [{ code: 'door_count', text: 'New map.' }],
  })
  replaceMap()
  await screen.findByText('New map.')
  await act(async () => old.resolve(issues('Old map.')))
  expect(screen.queryByText('Old map.')).toBeNull()
})

test('while a map is being made, Generate is disabled and edits are ignored', async () => {
  const cells = await generateMap()
  const result = later<client.GenerateResult>()
  vi.mocked(client.generate).mockReturnValueOnce(result.promise)
  replaceMap()
  const button = screen.getByRole('button', { name: 'Generating…' })
  expect(button).toHaveProperty('disabled', true)
  fireEvent.click(button)
  expect(client.generate).toHaveBeenCalledTimes(2)

  fireEvent.click(screen.getByRole('button', { name: '2 · Edit' }))
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  expect(client.validate).not.toHaveBeenCalled()
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · floor')

  await act(async () =>
    result.resolve(await vi.mocked(client.generate).mock.results[0].value),
  )
  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  await screen.findByRole('button', { name: 'Generate map' })
})

test('an error goes away once a later edit validates', async () => {
  vi.mocked(client.validate)
    .mockRejectedValueOnce(new Error('backend down'))
    .mockResolvedValueOnce(issues('Fine again.'))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByRole('alert')
  fireEvent.click(cells[10])
  await screen.findByText('Fine again.')
  expect(screen.queryByRole('alert')).toBeNull()
})

test('the seed is kept and shown', async () => {
  const random = vi.spyOn(Math, 'random').mockReturnValue(0.5)
  await generateMap()
  random.mockRestore()
  expect(screen.getByText('1073741824').parentElement!.textContent).toBe(
    'Seed 1073741824',
  )
  expect(client.generate).toHaveBeenCalledWith(expect.anything(), 1073741824)
})

test('a failed Generate keeps the reply for the edit before it', async () => {
  const pending = later<ValidationResult>()
  vi.mocked(client.validate).mockReturnValueOnce(pending.promise)
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  vi.mocked(client.generate).mockRejectedValueOnce(new Error('generate down'))
  replaceMap()
  await screen.findByRole('alert')
  await act(async () => pending.resolve(issues('After the edit.')))
  screen.getByText('After the edit.')
})

test('a good validation does not clear a Generate error', async () => {
  vi.mocked(client.validate).mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  vi.mocked(client.generate).mockRejectedValueOnce(new Error('generate down'))
  replaceMap()
  await screen.findByRole('alert')
  fireEvent.click(screen.getByRole('button', { name: '2 · Edit' }))
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByText('Fine.')
  expect(screen.getByRole('alert').textContent).toContain('generate down')
})

test('a new map clears a validation error from the old map', async () => {
  const failing = later<ValidationResult>()
  vi.mocked(client.validate).mockReturnValueOnce(failing.promise)
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  const result = later<client.GenerateResult>()
  vi.mocked(client.generate).mockReturnValueOnce(result.promise)
  replaceMap()
  await act(async () => failing.reject(new Error('backend down')))
  screen.getByRole('alert')
  await act(async () =>
    result.resolve(await vi.mocked(client.generate).mock.results[0].value),
  )
  await screen.findAllByRole('gridcell')
  expect(screen.queryByRole('alert')).toBeNull()
})

test('a failed validation does not replace a Generate error', async () => {
  vi.mocked(client.validate)
    .mockRejectedValueOnce(new Error('backend down'))
    .mockResolvedValueOnce(issues('Fine.'))
  const cells = await generateMap()
  vi.mocked(client.generate).mockRejectedValueOnce(new Error('generate down'))
  replaceMap()
  await screen.findByRole('alert')
  fireEvent.click(screen.getByRole('button', { name: '2 · Edit' }))
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await waitFor(() => expect(screen.getAllByRole('alert')).toHaveLength(2))
  fireEvent.click(cells[10])
  await screen.findByText('Fine.')
  const [alert] = screen.getAllByRole('alert')
  expect(alert.textContent).toContain('generate down')
  expect(screen.getAllByRole('alert')).toHaveLength(1)
})

// Stubs the browser download, which jsdom can't do. Returns the clicked links.
function stubDownload() {
  URL.createObjectURL = vi.fn(() => 'blob:map')
  URL.revokeObjectURL = vi.fn()
  const clicked: HTMLAnchorElement[] = []
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    clicked.push(this)
  })
  return clicked
}

test('export downloads a zip for the map and frees its URL later', async () => {
  const clicked = stubDownload()
  const timers = vi.spyOn(window, 'setTimeout')
  const zip = new Blob(['zip'], { type: 'application/zip' })
  vi.mocked(client.exportMap).mockResolvedValue(zip)
  await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'Export for Tiled' }))
  await waitFor(() => expect(clicked).toHaveLength(1))
  const [spec, map] = vi.mocked(client.exportMap).mock.lastCall!
  expect(spec.kit).toBe('dungeon')
  expect(map.width).toBe(4)
  expect(URL.createObjectURL).toHaveBeenCalledWith(zip)
  expect(clicked[0].download).toBe('tilemuse-map.zip')

  // Freed a minute later, not right away, so slower browsers can still read the file.
  expect(URL.revokeObjectURL).not.toHaveBeenCalled()
  const free = timers.mock.calls.find(([, delay]) => delay === 60_000)?.[0]
  expect(free).toBeDefined()
  ;(free as () => void)()
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:map')
})

test('an export error goes away when export is tried again', async () => {
  stubDownload()
  vi.mocked(client.exportMap)
    .mockRejectedValueOnce(new Error('export failed'))
    .mockResolvedValueOnce(new Blob(['zip'], { type: 'application/zip' }))
  await generateMap()
  const exportButton = screen.getByRole('button', { name: 'Export for Tiled' })
  fireEvent.click(exportButton)
  await screen.findByRole('alert')
  fireEvent.click(exportButton)
  await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
})

test('the editor shows the chat and the spec in its side rail', async () => {
  await generateMap()
  const rail = screen.getByRole('complementary', { name: 'Map details' })
  // Chat is open first, with the interview that led to the map.
  expect(within(rail).getByRole('tab', { name: 'Chat' })).toHaveProperty(
    'ariaSelected',
    'true',
  )
  within(rail).getByText('room')
  within(rail).getByText('The spec is ready.')
  fireEvent.click(within(rail).getByRole('tab', { name: 'Spec' }))
  within(rail).getByText('Dungeon. Mood: quiet. 4×4 tiles, 1 door.')
})

// Opens the Spec tab, sets the doors, and applies the change.
function applyDoors(doors: number) {
  const rail = screen.getByRole('complementary', { name: 'Map details' })
  fireEvent.click(within(rail).getByRole('tab', { name: 'Spec' }))
  fireEvent.change(within(rail).getByLabelText('Number of doors'), {
    target: { value: String(doors) },
  })
  fireEvent.click(
    within(rail).getByRole('button', { name: 'Apply and regenerate' }),
  )
  return rail
}

test('a changed spec regenerates the map with the same seed, once the user agrees', async () => {
  await generateMap()
  const [, seed] = vi.mocked(client.generate).mock.lastCall!
  applyDoors(2)
  // Asked even though the map has no edits.
  const dialog = screen.getByRole('alertdialog', {
    name: 'Regenerate the map?',
  })
  within(dialog).getByText(/Your edits to this map will be lost/)
  fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  expect(client.generate).toHaveBeenCalledTimes(1)
  applyDoors(2)
  fireEvent.click(screen.getByRole('button', { name: 'Regenerate' }))
  await waitFor(() =>
    expect(client.generate).toHaveBeenLastCalledWith(
      { ...SPEC, doors: 2 },
      seed,
    ),
  )
  await within(
    screen.getByRole('complementary', { name: 'Map details' }),
  ).findByText('Dungeon. Mood: quiet. 4×4 tiles, 2 doors.')
  // The chat stays.
  within(screen.getByRole('complementary', { name: 'Map details' })).getByText(
    'room',
  )
})

test('a spec applied in the Spec tab is the one the interview continues from', async () => {
  await generateMap()
  applyDoors(2)
  fireEvent.click(screen.getByRole('button', { name: 'Regenerate' }))
  await within(
    screen.getByRole('complementary', { name: 'Map details' }),
  ).findByText('Dungeon. Mood: quiet. 4×4 tiles, 2 doors.')
  expect(screen.queryByText(/The interview changed the spec/)).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'more light' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await waitFor(() => expect(client.interview).toHaveBeenCalledTimes(2))
  expect(vi.mocked(client.interview).mock.lastCall![1]).toEqual({
    ...SPEC,
    doors: 2,
  })
})

test('the Spec tab applies nothing while an interview turn runs', async () => {
  await generateMap()
  vi.mocked(client.interview).mockReturnValueOnce(new Promise(() => {}))
  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'more light' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  fireEvent.click(screen.getByRole('button', { name: '2 · Edit' }))
  const rail = applyDoors(2)
  expect(
    within(rail).getByRole('button', { name: 'Apply and regenerate' }),
  ).toHaveProperty('disabled', true)
  expect(screen.queryByRole('alertdialog')).toBeNull()
})

test('a zone size the interview sends as null is no change to apply', async () => {
  const zoned = { ...SPEC, zones: [{ kind: 'library' as const, count: 1 }] }
  vi.mocked(client.interview).mockResolvedValueOnce({
    type: 'done',
    message: 'The spec is ready.',
    question: null,
    draft: zoned,
    spec: zoned,
  })
  await generateMap()
  vi.mocked(client.interview).mockResolvedValueOnce({
    type: 'done',
    message: 'Nothing changed.',
    question: null,
    draft: {
      ...zoned,
      zones: [{ ...zoned.zones[0], width: null, height: null }],
    },
    spec: {
      ...zoned,
      zones: [{ ...zoned.zones[0], width: null, height: null }],
    },
  })
  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'anything else?' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await screen.findByText('Nothing changed.')
  expect(screen.queryByText(/The interview changed the spec/)).toBeNull()
})

test('a spec changed in the interview waits in the Spec tab, to apply with the same seed', async () => {
  await generateMap()
  const [, seed] = vi.mocked(client.generate).mock.lastCall!
  const three = { ...SPEC, doors: 3 }
  vi.mocked(client.interview).mockResolvedValueOnce({
    type: 'done',
    message: 'Three doors, then.',
    question: null,
    draft: three,
    spec: three,
  })
  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'three doors' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await screen.findByText('Three doors, then.')

  fireEvent.click(screen.getByRole('button', { name: '2 · Edit' }))
  const rail = screen.getByRole('complementary', { name: 'Map details' })
  fireEvent.click(within(rail).getByRole('tab', { name: 'Spec' }))
  within(rail).getByText(/The interview changed the spec/)
  expect(
    (within(rail).getByLabelText('Number of doors') as HTMLInputElement).value,
  ).toBe('3')
  expect(client.generate).toHaveBeenCalledTimes(1)

  fireEvent.click(
    within(rail).getByRole('button', { name: 'Apply and regenerate' }),
  )
  fireEvent.click(screen.getByRole('button', { name: 'Regenerate' }))
  await waitFor(() =>
    expect(client.generate).toHaveBeenLastCalledWith(three, seed),
  )
  await waitFor(() =>
    expect(
      within(rail).queryByText(/The interview changed the spec/),
    ).toBeNull(),
  )
})

test('a spec the backend rejects shows the error by its field and keeps the map', async () => {
  await generateMap()
  vi.mocked(client.generate).mockRejectedValueOnce(
    Object.assign(new Error('/api/generate failed: 422'), {
      status: 422,
      detail: [
        {
          loc: ['body', 'spec'],
          msg: '9 doors do not fit',
          ctx: { field: 'doors' },
        },
      ],
    }),
  )
  const rail = applyDoors(9)
  fireEvent.click(screen.getByRole('button', { name: 'Regenerate' }))
  await within(rail).findByText('9 doors do not fit')
  // The change stays to fix, and the map and the spec it was made from stay too.
  expect(within(rail).getByLabelText('Number of doors')).toHaveProperty(
    'value',
    '9',
  )
  expect(screen.getAllByRole('gridcell')).toHaveLength(16)
  expect(screen.queryByText(/api\/generate failed/)).toBeNull()
})

test('the seed and Export show only on the editor', async () => {
  render(<App />)
  expect(screen.queryByRole('button', { name: 'Export for Tiled' })).toBeNull()
  cleanup()
  await generateMap()
  screen.getByRole('button', { name: 'Export for Tiled' })
  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  expect(screen.queryByRole('button', { name: 'Export for Tiled' })).toBeNull()
})

// The seed in the top bar is a button that says what it does.
const seedButton = (seed: number) =>
  `Seed ${seed}. Change it to regenerate the map.`

// Opens the seed dialog by clicking the seed in the top bar.
function openSeed(seed: number) {
  fireEvent.click(screen.getByRole('button', { name: seedButton(seed) }))
  return screen.getByRole('dialog', { name: 'Regenerate the map' })
}

test('the seed dialog regenerates the map from the same spec with the chosen seed', async () => {
  vi.spyOn(Math, 'random').mockReturnValue(0.5)
  await generateMap()
  const dialog = openSeed(2 ** 30)
  const input = within(dialog).getByLabelText('Seed')
  expect(input).toHaveProperty('value', String(2 ** 30))

  const next = later<client.GenerateResult>()
  vi.mocked(client.generate).mockReturnValueOnce(next.promise)
  fireEvent.change(input, { target: { value: '42' } })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Regenerate' }))
  expect(client.generate).toHaveBeenLastCalledWith(SPEC, 42)
  expect(screen.queryByRole('dialog')).toBeNull()
  // The seed can't be changed again until the new map arrives.
  expect(
    screen.getByRole('button', { name: seedButton(2 ** 30) }),
  ).toHaveProperty('disabled', true)
  await act(async () =>
    next.resolve(await vi.mocked(client.generate).mock.results[0].value),
  )
  screen.getByRole('button', { name: seedButton(42) })
  // The chat that led to the spec is still there.
  within(screen.getByRole('complementary', { name: 'Map details' })).getByText(
    'room',
  )
})

test('Random picks a new seed, and Cancel leaves the map as it is', async () => {
  const random = vi.spyOn(Math, 'random').mockReturnValue(0.5)
  await generateMap()
  const dialog = openSeed(2 ** 30)
  random.mockReturnValue(0.25)
  fireEvent.click(within(dialog).getByRole('button', { name: 'Random' }))
  expect(within(dialog).getByLabelText('Seed')).toHaveProperty(
    'value',
    String(2 ** 29),
  )
  fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(client.generate).toHaveBeenCalledTimes(1)
  screen.getByRole('button', { name: seedButton(2 ** 30) })
})

test('Show on map outlines the issue cell until the issues change', async () => {
  vi.mocked(client.generate).mockResolvedValue({
    ...(await client.generate(SPEC, 0)),
    violations: [
      { code: 'door_unreachable', x: 1, y: 0, details: {}, blocking: true },
    ],
    explanations: [
      {
        code: 'door_unreachable',
        text: "The door at (1, 0) can't be reached.",
      },
    ],
  })
  const door = {
    code: 'door_unreachable',
    x: 1,
    y: 0,
    details: {},
    blocking: true,
  }
  vi.mocked(client.validate)
    // The first edit adds a new hard-rule problem, so it is undone.
    .mockResolvedValueOnce({
      violations: [
        door,
        { code: 'object_on_wall', x: 2, y: 1, details: {}, blocking: true },
      ],
      explanations: [
        {
          code: 'door_unreachable',
          text: "The door at (1, 0) can't be reached.",
        },
        { code: 'object_on_wall', text: 'In a wall.' },
      ],
    })
    .mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  const issues_ = screen.getByRole('region', { name: /Issues/ })
  within(issues_).getByText("The door at (1, 0) can't be reached.")
  fireEvent.click(within(issues_).getByRole('button', { name: 'Show on map' }))
  expect(cells[1].style.boxShadow).not.toBe('')
  expect(cells[0].style.boxShadow).toBe('')

  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[10])
  await screen.findByText(/Edit undone/)
  // The map and its issues are as before, so the outline stays.
  expect(cells[1].style.boxShadow).not.toBe('')

  fireEvent.click(cells[6])
  await screen.findByText('Fine.')
  expect(cells[1].style.boxShadow).toBe('')
})

const cellsOf = (cells: HTMLElement[]) =>
  cells.map((c) => c.getAttribute('aria-label')?.split(' · ')[1])

test('Undo steps back through kept edits one at a time, with their issues', async () => {
  vi.mocked(client.validate)
    .mockResolvedValueOnce(issues('First.'))
    .mockResolvedValueOnce(blocked(true)) // Undone at once, so not a step.
    .mockResolvedValueOnce(issues('Second.'))
  const cells = await generateMap()
  const undo = screen.getByRole('button', { name: 'Undo' })
  expect(undo).toHaveProperty('disabled', true)
  const fresh = cellsOf(cells)

  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByText('First.')
  const first = cellsOf(cells)
  fireEvent.click(cells[10])
  await screen.findByText(/Edit undone/)
  fireEvent.click(cells[10])
  await screen.findByText('Second.')

  fireEvent.click(undo)
  expect(cellsOf(cells)).toEqual(first)
  screen.getByText('First.')
  fireEvent.click(undo)
  expect(cellsOf(cells)).toEqual(fresh)
  screen.getByText('No issues found.')
  expect(undo).toHaveProperty('disabled', true)
  expect(client.validate).toHaveBeenCalledTimes(3)
})

test('Ctrl+Z and Cmd+Z undo, but not while typing in a field', async () => {
  vi.mocked(client.validate).mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  const fresh = cellsOf(cells)
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  for (const i of [6, 10]) {
    fireEvent.click(cells[i])
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Undo' })).toHaveProperty(
        'disabled',
        false,
      ),
    )
  }
  const edited = cellsOf(cells)

  fireEvent.click(screen.getByRole('tab', { name: 'Spec' }))
  fireEvent.keyDown(screen.getByLabelText('Number of doors'), {
    key: 'z',
    ctrlKey: true,
  })
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true, shiftKey: true })
  expect(cellsOf(cells)).toEqual(edited)

  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  expect(cells[10].getAttribute('aria-label')).toBe('(2, 2) · floor')
  // A checkbox has no text of its own to undo.
  fireEvent.keyDown(screen.getByRole('checkbox', { name: 'ground' }), {
    key: 'Z',
    metaKey: true,
  })
  expect(cellsOf(cells)).toEqual(fresh)
})

test('a new map clears what Undo can go back to', async () => {
  vi.mocked(client.validate).mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByText('Fine.')
  replaceMap()
  await waitFor(() => expect(client.generate).toHaveBeenCalledTimes(2))
  await waitFor(() => expect(screen.queryByText('Fine.')).toBeNull())
  expect(screen.getByRole('button', { name: 'Undo' })).toHaveProperty(
    'disabled',
    true,
  )
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  const after = await screen.findAllByRole('gridcell')
  expect(after[6].getAttribute('aria-label')).toBe('(2, 1) · floor')
})

// Shrinks the map at these cells, waiting for each edit to be kept.
async function shrinks(cells: HTMLElement[], at: number[]) {
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  for (const i of at) {
    const before = vi.mocked(client.validate).mock.calls.length
    fireEvent.click(cells[i])
    await waitFor(() =>
      expect(client.validate).toHaveBeenCalledTimes(before + 1),
    )
    await waitFor(() =>
      expect(cells[i].getAttribute('aria-label')).toContain('wall'),
    )
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Undo' })).toHaveProperty(
        'disabled',
        false,
      ),
    )
  }
}

test('Redo steps forward through undone edits one at a time, with their issues', async () => {
  vi.mocked(client.validate)
    .mockResolvedValueOnce(issues('First.'))
    .mockResolvedValueOnce(issues('Second.'))
  const cells = await generateMap()
  const redo = screen.getByRole('button', { name: 'Redo' })
  expect(redo).toHaveProperty('disabled', true)
  await shrinks(cells, [6, 10])
  const second = cellsOf(cells)
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  const undo = screen.getByRole('button', { name: 'Undo' })
  fireEvent.click(undo)
  const first = cellsOf(cells)
  fireEvent.click(undo)
  screen.getByText('No issues found.')

  fireEvent.click(redo)
  expect(cellsOf(cells)).toEqual(first)
  screen.getByText('First.')
  fireEvent.click(redo)
  expect(cellsOf(cells)).toEqual(second)
  screen.getByText('Second.')
  expect(redo).toHaveProperty('disabled', true)
  expect(client.validate).toHaveBeenCalledTimes(2)
})

test('Ctrl+Shift+Z, Cmd+Shift+Z, and Ctrl+Y redo, but not while typing in a field', async () => {
  vi.mocked(client.validate).mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  await shrinks(cells, [6, 10, 9])
  const edited = cellsOf(cells)
  for (let i = 0; i < 3; i++)
    fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  const fresh = cellsOf(cells)

  fireEvent.click(screen.getByRole('tab', { name: 'Spec' }))
  fireEvent.keyDown(screen.getByLabelText('Number of doors'), {
    key: 'y',
    ctrlKey: true,
  })
  expect(cellsOf(cells)).toEqual(fresh)

  fireEvent.keyDown(window, { key: 'Z', ctrlKey: true, shiftKey: true })
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · wall')
  fireEvent.keyDown(window, { key: 'Z', metaKey: true, shiftKey: true })
  expect(cells[10].getAttribute('aria-label')).toBe('(2, 2) · wall')
  fireEvent.keyDown(window, { key: 'y', ctrlKey: true })
  expect(cellsOf(cells)).toEqual(edited)
})

test('a new kept edit clears Redo, but an edit undone for a hard rule does not', async () => {
  vi.mocked(client.validate)
    .mockResolvedValueOnce(issues('First.'))
    .mockResolvedValueOnce(blocked(true))
    .mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  await shrinks(cells, [6])
  fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
  const redo = screen.getByRole('button', { name: 'Redo' })
  expect(redo).toHaveProperty('disabled', false)

  fireEvent.click(cells[10])
  await screen.findByText(/Edit undone/)
  expect(redo).toHaveProperty('disabled', false)

  fireEvent.click(cells[9])
  await screen.findByText('Fine.')
  expect(redo).toHaveProperty('disabled', true)
  fireEvent.keyDown(window, { key: 'y', ctrlKey: true })
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · floor')
})

test('a new map clears what Redo can go forward to', async () => {
  vi.mocked(client.validate).mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  await shrinks(cells, [6])
  fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
  replaceMap()
  await waitFor(() => expect(client.generate).toHaveBeenCalledTimes(2))
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Redo' })).toHaveProperty(
      'disabled',
      true,
    ),
  )
  fireEvent.keyDown(window, { key: 'y', ctrlKey: true })
  const after = await screen.findAllByRole('gridcell')
  expect(after[6].getAttribute('aria-label')).toBe('(2, 1) · floor')
})

test('Undo waits while an edit is checked', async () => {
  const second = later<ValidationResult>()
  vi.mocked(client.validate)
    .mockResolvedValueOnce(issues('First.'))
    .mockReturnValueOnce(second.promise)
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByText('First.')
  fireEvent.click(cells[10])
  expect(screen.getByRole('button', { name: 'Undo' })).toHaveProperty(
    'disabled',
    true,
  )
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  expect(cells[10].getAttribute('aria-label')).toBe('(2, 2) · wall')
  await act(async () => second.resolve(issues('Second.')))
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  expect(cells[10].getAttribute('aria-label')).toBe('(2, 2) · floor')
  expect(cells[6].getAttribute('aria-label')).toBe('(2, 1) · wall')
})

// Closes the page and opens it again, as a reload does. Only localStorage carries over.
function reload() {
  cleanup()
  render(<App />)
}

test('a reload keeps the map but not what Undo or Redo can go to', async () => {
  vi.mocked(client.validate).mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByText('Fine.')
  fireEvent.click(cells[10])
  await waitFor(() => expect(client.validate).toHaveBeenCalledTimes(2))
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'Undo' })).toHaveProperty(
      'disabled',
      false,
    ),
  )
  fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
  reload()
  const after = await screen.findAllByRole('gridcell')
  expect(screen.getByRole('button', { name: 'Undo' })).toHaveProperty(
    'disabled',
    true,
  )
  expect(screen.getByRole('button', { name: 'Redo' })).toHaveProperty(
    'disabled',
    true,
  )
  expect(after[6].getAttribute('aria-label')).toBe('(2, 1) · wall')
  expect(after[10].getAttribute('aria-label')).toBe('(2, 2) · floor')
})

test('a reload keeps the chat, the spec, and the edited map', async () => {
  vi.mocked(client.validate).mockResolvedValue(issues('Fine.'))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  await screen.findByText('Fine.')

  reload()
  // Back on the editor, with the edit and its issues.
  const after = await screen.findAllByRole('gridcell')
  expect(after[6].getAttribute('aria-label')).toBe('(2, 1) · wall')
  screen.getByText('Fine.')
  fireEvent.click(screen.getByRole('button', { name: '1 · Interview' }))
  expect(screen.getByRole('log').textContent).toContain('The spec is ready.')
  expect(screen.getByRole('button', { name: 'Generate map' })).toHaveProperty(
    'disabled',
    false,
  )
})

test('a reload during a turn drops the message waiting for its reply', async () => {
  vi.mocked(client.interview).mockReturnValueOnce(new Promise(() => {}))
  render(<App />)
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'room' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  reload()
  expect(screen.getByRole('log').textContent).not.toContain('room')
  expect(screen.getByRole('button', { name: 'Send' })).toHaveProperty(
    'disabled',
    true, // Empty composer, but not stuck: typing enables it.
  )
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'room' },
  })
  expect(screen.getByRole('button', { name: 'Send' })).toHaveProperty(
    'disabled',
    false,
  )
})

test('a reload while an edit is checked keeps the map before it', async () => {
  vi.mocked(client.validate).mockReturnValueOnce(new Promise(() => {}))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  reload()
  // The edit might have been undone, so it wasn't saved.
  expect(
    (await screen.findAllByRole('gridcell'))[5].getAttribute('aria-label'),
  ).toBe('(1, 1) · floor')
})

test('start over asks first, and cancel keeps everything', async () => {
  await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
  const dialog = screen.getByRole('alertdialog', { name: 'Start over?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  expect(screen.queryByRole('alertdialog')).toBeNull()
  expect(screen.getAllByRole('gridcell')).toHaveLength(16)
})

test('start over with nothing to lose does not ask', () => {
  render(<App />)
  fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
  expect(screen.queryByRole('alertdialog')).toBeNull()
})

test('start over also clears the saved work', async () => {
  await generateMap()
  startOver()
  reload()
  expect(screen.queryAllByRole('gridcell')).toHaveLength(0)
  expect(screen.getByRole('log').textContent).not.toContain(
    'The spec is ready.',
  )
})

test('a new map over the one made asks first, edited or not', async () => {
  await generateMap()
  regenerate()
  const dialog = screen.getByRole('alertdialog', { name: 'Replace the map?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  expect(client.generate).toHaveBeenCalledTimes(1)

  replaceMap()
  await waitFor(() => expect(client.generate).toHaveBeenCalledTimes(2))
})

test('start over asks while the first message waits for its reply', () => {
  vi.mocked(client.interview).mockReturnValueOnce(new Promise(() => {}))
  render(<App />)
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'room' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
  screen.getByRole('alertdialog', { name: 'Start over?' })
})

test('a new map while an edit is checked asks first', async () => {
  vi.mocked(client.validate).mockReturnValueOnce(new Promise(() => {}))
  const cells = await generateMap()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  regenerate()
  screen.getByRole('alertdialog', { name: 'Replace the map?' })
  expect(client.generate).toHaveBeenCalledTimes(1)
})

test('a reply that finishes while a map is made is kept across a reload', async () => {
  render(<App />)
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'room' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await screen.findByText('The spec is ready.')
  // A second answer is on its way when Generate map is pressed with the spec so far.
  const reply = later<client.InterviewDone>()
  vi.mocked(client.interview).mockReturnValueOnce(reply.promise)
  vi.mocked(client.generate).mockReturnValueOnce(new Promise(() => {}))
  fireEvent.change(screen.getByLabelText('Message'), {
    target: { value: 'darker' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  fireEvent.click(screen.getByRole('button', { name: 'Generate map' }))
  // The map is being made, so saving waits for it, as the reply arrives.
  expect(client.generate).toHaveBeenCalledOnce()
  screen.getByRole('button', { name: 'Generating…' })
  await act(async () =>
    reply.resolve({
      type: 'done',
      message: 'Made it darker.',
      question: null,
      draft: SPEC,
      spec: SPEC,
    }),
  )
  reload()
  expect(screen.getByRole('log').textContent).toContain('Made it darker.')
})

test('a new seed keeps the changes not yet applied in the Spec tab', async () => {
  vi.spyOn(Math, 'random').mockReturnValue(0.5)
  await generateMap()
  const rail = screen.getByRole('complementary', { name: 'Map details' })
  fireEvent.click(within(rail).getByRole('tab', { name: 'Spec' }))
  fireEvent.change(within(rail).getByLabelText('Number of doors'), {
    target: { value: '2' },
  })
  const dialog = openSeed(2 ** 30)
  fireEvent.change(within(dialog).getByLabelText('Seed'), {
    target: { value: '42' },
  })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Regenerate' }))
  await screen.findByRole('button', { name: seedButton(42) })
  expect(within(rail).getByLabelText('Number of doors')).toHaveProperty(
    'value',
    '2',
  )
})

test('the toast goes away on its own', async () => {
  vi.mocked(client.validate)
    .mockResolvedValueOnce(blocked(true))
    .mockResolvedValueOnce(issues('Fine.'))
  const cells = await generateMap()
  // Only fake time from here, so a slow machine's real time doesn't run the toast's wait.
  vi.useFakeTimers()
  fireEvent.click(screen.getByRole('button', { name: 'shrink' }))
  fireEvent.click(cells[6])
  // Lets the check reply, and the toast start its wait, with time stopped.
  await act(async () => {})
  await act(async () => {})
  expect(screen.queryByText(/Edit undone/)).not.toBeNull()
  act(() => vi.advanceTimersByTime(TOAST_MS - 1))
  expect(screen.queryByText(/Edit undone/)).not.toBeNull()
  act(() => vi.advanceTimersByTime(1))
  expect(screen.queryByText(/Edit undone/)).toBeNull()
  vi.useRealTimers()
})
