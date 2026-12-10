// Saves the user's work in localStorage, so a reload or a closed tab doesn't lose it.
import type {
  Building,
  Explanation,
  GameMap,
  MapSpec,
  Violation,
} from './api/client'
import type { InterviewState } from './features/interview/Interview'
import type { Turn } from './features/interview/Transcript'

// Bump the version when the saved shape changes. An older save is then dropped, not misread.
export const STORAGE_KEY = 'tilemuse.session.v1'

// The map on the editor screen and what it was made from.
export type EditorState = {
  spec: MapSpec
  seed: number
  map: GameMap
  violations: Violation[]
  explanations: Explanation[]
  // The chat as it stood when the map was made.
  chat: Turn[]
  // True once an edit is kept, so a new map asks before replacing it.
  edited: boolean
}

export type Session = {
  screen: 'interview' | 'editor'
  interview: InterviewState
  editor: EditorState | null
}

export const EMPTY_SESSION: Session = {
  screen: 'interview',
  interview: { turns: [], draft: {}, spec: null },
  editor: null,
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v)

const isStrings = (v: unknown): v is string[] =>
  Array.isArray(v) && v.every((s) => typeof s === 'string')

const isQuestion = (v: unknown) =>
  v === null ||
  (isObject(v) && typeof v.reason === 'string' && isStrings(v.suggestions))

const isTurns = (v: unknown): v is Turn[] =>
  Array.isArray(v) &&
  v.every(
    (t) =>
      isObject(t) &&
      typeof t.content === 'string' &&
      (t.role === 'user' || (t.role === 'assistant' && isQuestion(t.question))),
  )

// These checks are enough for the screens to draw a save without crashing. The backend
// checks the rest on the next request.

// Tile values: floor, wall, door, void.
const isTile = (v: unknown) => v === 0 || v === 1 || v === 2 || v === 3

const isMap = (v: unknown): v is GameMap =>
  isObject(v) &&
  Number.isInteger(v.width) &&
  Number.isInteger(v.height) &&
  Array.isArray(v.tiles) &&
  v.tiles.length === v.height &&
  v.tiles.every(
    (row) => Array.isArray(row) && row.length === v.width && row.every(isTile),
  ) &&
  Array.isArray(v.objects) &&
  v.objects.every(
    (o) =>
      isObject(o) &&
      typeof o.kind === 'string' &&
      Number.isInteger(o.x) &&
      Number.isInteger(o.y),
  )

const isSpec = (v: unknown): v is MapSpec =>
  isObject(v) &&
  typeof v.theme === 'string' &&
  typeof v.mood === 'string' &&
  typeof v.kit === 'string' &&
  Number.isInteger(v.width) &&
  Number.isInteger(v.height) &&
  Number.isInteger(v.doors) &&
  Array.isArray(v.objects) &&
  v.objects.every(isObject) &&
  Array.isArray(v.rules) &&
  v.rules.every(isObject)

// A spec saved before a field existed gets the backend's default for it, as /api/generate
// would, so the Spec tab can show and edit it.
const withDefaults = (spec: Partial<MapSpec>): MapSpec =>
  ({
    shape: 'rect',
    boundary: 'wall',
    decor: 'none',
    zones: [],
    ...spec,
  }) as MapSpec

const isViolations = (v: unknown): v is Violation[] =>
  Array.isArray(v) &&
  v.every(
    (x) => isObject(x) && typeof x.code === 'string' && isObject(x.details),
  )

const isExplanations = (v: unknown): v is Explanation[] =>
  Array.isArray(v) &&
  v.every(
    (x) =>
      isObject(x) && typeof x.code === 'string' && typeof x.text === 'string',
  )

function readInterview(v: unknown): InterviewState | null {
  if (!isObject(v) || !isTurns(v.turns) || !isObject(v.draft)) return null
  if (v.spec !== null && !isSpec(v.spec)) return null
  return {
    turns: v.turns,
    draft: v.draft,
    spec: v.spec && withDefaults(v.spec),
  }
}

// A map saved when animals belonged to a pen, `dx` and `dy` from its top-left, has them on the
// map instead, on the same cells.
type OldPen = Building & {
  animals?: {
    kind: GameMap['animals'][number]['kind']
    dx: number
    dy: number
  }[]
}
function liftAnimals(map: GameMap): GameMap {
  const pens = (map.buildings ?? []) as OldPen[]
  if (!pens.some((b) => b.animals)) return map
  return {
    ...map,
    buildings: pens.map(({ kind, x, y, width, height, door }) => ({
      kind,
      x,
      y,
      width,
      height,
      door,
    })),
    animals: [
      ...(map.animals ?? []),
      ...pens.flatMap((b) =>
        (b.animals ?? []).map((a) => ({
          kind: a.kind,
          x: b.x + a.dx,
          y: b.y + a.dy,
        })),
      ),
    ],
  }
}

function readEditor(v: unknown): EditorState | null {
  if (
    !isObject(v) ||
    !isSpec(v.spec) ||
    !Number.isInteger(v.seed) ||
    !isMap(v.map) ||
    !isViolations(v.violations) ||
    !isExplanations(v.explanations) ||
    !isTurns(v.chat) ||
    typeof v.edited !== 'boolean'
  )
    return null
  return {
    spec: withDefaults(v.spec),
    seed: v.seed as number,
    map: liftAnimals(v.map),
    violations: v.violations,
    explanations: v.explanations,
    chat: v.chat,
    edited: v.edited,
  }
}

// The saved session, or an empty one if there is none or it can't be read. `localStorage` is
// read inside the try, since a browser that blocks storage throws on reading it at all.
export function loadSession(storage?: Storage): Session {
  try {
    const raw = (storage ?? localStorage).getItem(STORAGE_KEY)
    if (raw === null) return EMPTY_SESSION
    const saved: unknown = JSON.parse(raw)
    if (!isObject(saved)) return EMPTY_SESSION
    const interview = readInterview(saved.interview)
    if (!interview) return EMPTY_SESSION
    // A broken map is dropped, but the chat is kept: it can make the map again.
    const editor = saved.editor === null ? null : readEditor(saved.editor)
    const screen = saved.screen === 'editor' && editor ? 'editor' : 'interview'
    return { screen, interview, editor }
  } catch {
    return EMPTY_SESSION
  }
}

// Saving can fail, for example when storage is full or turned off. The app still works; the
// work is just not kept across a reload.
export function saveSession(session: Session, storage?: Storage): void {
  try {
    ;(storage ?? localStorage).setItem(STORAGE_KEY, JSON.stringify(session))
  } catch {
    // Nothing to do: see above.
  }
}
