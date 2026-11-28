import { beforeEach, expect, test } from 'vitest'
import type { MapSpec } from './api/client'
import {
  EMPTY_SESSION,
  STORAGE_KEY,
  loadSession,
  saveSession,
  type Session,
} from './session'

const SPEC: MapSpec = {
  theme: 'dungeon',
  mood: 'quiet',
  kit: 'dungeon',
  width: 2,
  height: 1,
  doors: 1,
  objects: [],
  rules: [],
}

const SESSION: Session = {
  screen: 'editor',
  interview: {
    turns: [
      { role: 'user', content: 'room' },
      { role: 'assistant', content: 'Ready.', question: null },
    ],
    draft: SPEC,
    spec: SPEC,
  },
  editor: {
    spec: SPEC,
    seed: 7,
    map: { width: 2, height: 1, tiles: [[1, 2]], objects: [] },
    violations: [],
    explanations: [],
    chat: [{ role: 'user', content: 'room' }],
    edited: true,
  },
}

beforeEach(() => localStorage.clear())

const store = (value: unknown) =>
  localStorage.setItem(STORAGE_KEY, JSON.stringify(value))

test('a saved session loads as it was', () => {
  saveSession(SESSION)
  expect(loadSession()).toEqual(SESSION)
})

test('nothing saved loads an empty session', () => {
  expect(loadSession()).toEqual(EMPTY_SESSION)
})

test('a save that is not JSON loads an empty session', () => {
  localStorage.setItem(STORAGE_KEY, '{not json')
  expect(loadSession()).toEqual(EMPTY_SESSION)
})

test('a save with a broken chat loads an empty session', () => {
  store({ ...SESSION, interview: { ...SESSION.interview, turns: [{}] } })
  expect(loadSession()).toEqual(EMPTY_SESSION)
})

test.each([
  ['a map of the wrong size', { map: { ...SESSION.editor!.map, width: 3 } }],
  [
    'a tile that is not a tile',
    { map: { ...SESSION.editor!.map, tiles: [[1, 'x']] } },
  ],
  ['a spec without a size', { spec: { ...SPEC, width: undefined } }],
  ['an issue without a code', { violations: [{ details: {} }] }],
])('%s drops the map, but keeps the chat', (_, broken) => {
  store({ ...SESSION, editor: { ...SESSION.editor, ...broken } })
  // Without a map there is no editor to go back to.
  expect(loadSession()).toEqual({
    screen: 'interview',
    interview: SESSION.interview,
    editor: null,
  })
})

test('a full or blocked storage does not stop the app', () => {
  const broken = {
    getItem: () => {
      throw new Error('blocked')
    },
    setItem: () => {
      throw new Error('full')
    },
  } as unknown as Storage
  expect(() => saveSession(SESSION, broken)).not.toThrow()
  expect(loadSession(broken)).toEqual(EMPTY_SESSION)
})
