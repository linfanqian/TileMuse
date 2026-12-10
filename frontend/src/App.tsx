import { useCallback, useEffect, useRef, useState } from 'react'
import {
  exportMap,
  generate,
  suggestRecipes,
  validate,
  type Explanation,
  type GameMap,
  type MapSpec,
  type ObjectKind,
  type Violation,
  type ZoneKind,
} from './api/client'
import ConfirmDialog from './features/confirm/ConfirmDialog'
import Interview, { type InterviewState } from './features/interview/Interview'
import SpecEditor from './features/interview/SpecEditor'
import Transcript, { type Turn } from './features/interview/Transcript'
import MapEditor from './features/editor/MapEditor'
import SideRail from './features/rail/SideRail'
import SeedDialog from './features/seed/SeedDialog'
import { randomSeed } from './features/seed/seed'
import ViolationList from './features/violations/ViolationList'
import {
  EMPTY_SESSION,
  loadSession,
  saveSession,
  type EditorState,
  type Session,
} from './session'
import './App.css'

type Screen = Session['screen']

// What the confirm dialog asks about: Start over, or a new map over the one made.
type Confirming =
  | { action: 'start-over' }
  | { action: 'generate'; spec: MapSpec; turns: Turn[] }
  | { action: 'apply'; spec: MapSpec }

const REVOKE_AFTER_MS = 60_000

// The most kept edits Undo can step back through.
const MAX_UNDO = 100
// How long the "Edit undone." toast shows if nothing clears it first.
export const TOAST_MS = 6_000
// How long the toast takes to fade out, at the end of TOAST_MS. As .fades in index.css.
const FADE_MS = 300

// A map as it stood on either side of a kept edit, with what App knew of it then, for Undo
// or Redo to go back to.
type Step = {
  map: GameMap
  violations: Violation[]
  explanations: Explanation[]
}

// True while the user types in a field, where Ctrl+Z and the redo keys are the field's own. A checkbox
// or a menu has no text to undo.
const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable ||
    !!target.closest(
      'textarea, input:not([type=checkbox], [type=radio], [type=button])',
    ))

// Names a violation by its rule, place, and object kind, but not its counts, so a hard-rule
// problem the map already had still matches after an edit changes how many objects are missing.
const sameProblem = (v: Violation) =>
  JSON.stringify([v.code, v.x, v.y, v.details.kind])

// Composes the features. Features never import each other; shared state lives here.
// Whether two specs describe the same scene, so zones suggested for one suit the other.
const sameScene = (a: MapSpec, b: MapSpec) =>
  a.kit === b.kit && a.theme === b.theme && a.mood === b.mood

export default function App() {
  // The work saved before the page was last closed or reloaded. Read once, on the first render.
  const [restored] = useState(loadSession)
  const [screen, setScreen] = useState<Screen>(restored.screen)
  // Start over remounts the interview with this key, so its chat and draft start empty.
  const [session, setSession] = useState(0)
  // The interview's chat and draft, kept here only to be saved.
  const [interviewState, setInterviewState] = useState<InterviewState>(
    restored.interview,
  )
  // True while an interview message waits for its reply. It isn't saved, but Start over
  // would still lose it.
  const [interviewPending, setInterviewPending] = useState(false)
  const [spec, setSpec] = useState<MapSpec | null>(
    restored.editor?.spec ?? null,
  )
  // The spec last applied in the Spec tab, for the interview to continue from.
  const [applied, setApplied] = useState<MapSpec | null>(null)
  // The interview's finished spec, while it differs from the map's: the Spec tab offers it.
  // A zone's size left unset is sent as null by the interview and left out by the Spec tab.
  // The interview doesn't suggest zones, so they don't count as a change.
  const plainSpec = (v: MapSpec) =>
    JSON.stringify({ ...v, recipes: undefined }, (_, x) => x ?? undefined)
  const pending =
    spec &&
    interviewState.spec &&
    plainSpec(interviewState.spec) !== plainSpec(spec)
      ? interviewState.spec
      : null
  const [map, setMap] = useState<GameMap | null>(restored.editor?.map ?? null)
  const [seed, setSeed] = useState<number | null>(restored.editor?.seed ?? null)
  // The zone kinds the kit fills in, as the editor's drawing lists them.
  const [zoneKinds, setZoneKinds] = useState<ZoneKind[]>([])
  // The object kinds the kit supports, as the editor's drawing lists them.
  const [objectKinds, setObjectKinds] = useState<ObjectKind[]>([])
  // True while the seed dialog is open, to regenerate the map with a chosen seed.
  const [seedOpen, setSeedOpen] = useState(false)
  const [confirming, setConfirming] = useState<Confirming | null>(null)
  // The interview chat that led to the map, shown in the editor's Chat tab.
  const [chat, setChat] = useState<Turn[]>(restored.editor?.chat ?? [])
  // The cell an issue's "Show on map" points at. Cleared when the issues change.
  const [shown, setShown] = useState<{ x: number; y: number } | null>(null)
  // Counts generated maps. A new map remounts the editor, so no hover or selection carries over.
  const [generation, setGeneration] = useState(0)
  // The issues of the map on screen. An edit is checked against its violations.
  const [violations, setViolations] = useState<Violation[]>(
    restored.editor?.violations ?? [],
  )
  const [explanations, setExplanations] = useState<Explanation[]>(
    restored.editor?.explanations ?? [],
  )
  // The maps before each kept edit, oldest first, for Undo, and the maps Undo went back from,
  // newest undone last, for Redo. A new kept edit clears Redo's; a new map clears both. Not
  // saved.
  const [past, setPast] = useState<Step[]>([])
  const [future, setFuture] = useState<Step[]>([])
  // Why the last edit was undone. Cleared by the next edit, a new map, or TOAST_MS later. Each
  // has its own id, so the same reason again shows afresh.
  const [undone, setUndone] = useState<{ text: string; id: number } | null>(
    null,
  )
  const undos = useRef(0)
  useEffect(() => {
    if (!undone) return
    const timer = setTimeout(() => setUndone(null), TOAST_MS)
    return () => clearTimeout(timer)
  }, [undone])
  // Two kinds of error, so neither can hide or clear the other. A validation error belongs to
  // the map on screen. An action error belongs to the last Generate or export.
  const [validateError, setValidateError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  // Why the last change to the spec failed, shown in the Spec tab.
  const [specError, setSpecError] = useState<unknown>(null)
  // True while a map is being made. Edits and a second Generate are ignored until it's done.
  const [busy, setBusy] = useState(false)
  // True while an edit is being checked. Edits wait for it, so each one is checked against a
  // map whose issues are known, and an undo never drops a later edit. Export waits too, so it
  // never saves an edit that may be undone. It is state, not a ref, so it turns false only
  // when the checked map is on screen.
  const [checking, setChecking] = useState(false)
  // Each edit, and each new map once it arrives, takes the next number. Only the newest one's
  // reply is shown, so a slow reply for an older map can't replace the current issues.
  const latest = useRef(0)
  // Bumped by Start over, so a map still being made for the old session is dropped.
  const current = useRef(0)

  // The editor as it last stood with no edit being checked and no map being made. Until then
  // the map on screen may still be undone or replaced, so this is what gets saved.
  const committedEditor = useRef<EditorState | null>(restored.editor)

  // Saves after every change, so a reload or a closed tab loses nothing. The interview is
  // saved even while the map is busy, so a reply that finishes then isn't lost.
  useEffect(() => {
    if (!busy && !checking)
      committedEditor.current =
        map && spec && seed !== null
          ? { spec, seed, map, violations, explanations, chat }
          : null
    saveSession({
      screen,
      interview: interviewState,
      editor: committedEditor.current,
    })
  }, [
    busy,
    checking,
    screen,
    interviewState,
    map,
    spec,
    seed,
    violations,
    explanations,
    chat,
  ])

  // If a reload happened before the scene's suggested zones arrived, ask for them once.
  useEffect(() => {
    const initial = restored.editor?.spec
    if (!initial || initial.recipes?.length) return
    const mine = current.current
    let active = true
    void suggestRecipes(initial)
      .catch(() => [])
      .then(
        (recipes) =>
          active &&
          mine === current.current &&
          recipes.length &&
          setSpec((s) =>
            s && sameScene(s, initial) && !s.recipes?.length
              ? { ...s, recipes }
              : s,
          ),
      )
    return () => {
      active = false
    }
  }, [restored])

  // From the interview, with its chat and a random seed. The seed dialog passes its seed and
  // no chat, so the old chat stays. The Spec tab passes the seed too, and `fromSpec` shows its
  // errors there, next to the fields.
  async function handleGenerate(
    nextSpec: MapSpec,
    {
      turns,
      seed: chosen,
      fromSpec = false,
    }: { turns?: Turn[]; seed?: number; fromSpec?: boolean } = {},
  ) {
    if (busy) return
    const mine = current.current
    setBusy(true)
    setActionError(null)
    setSpecError(null)
    // Suggested zones belong to a scene, so a new kit, theme, or mood asks for new ones,
    // alongside making the map. Without them, the editor offers the kit's zones alone.
    const target = {
      ...nextSpec,
      recipes: spec && sameScene(spec, nextSpec) ? (spec.recipes ?? []) : [],
    }
    const suggested = target.recipes.length
      ? null
      : suggestRecipes(target).catch(() => [])
    try {
      const nextSeed = chosen ?? randomSeed()
      const result = await generate(target, nextSeed)
      if (mine !== current.current) return
      // Only now is the old map replaced, so a failed Generate keeps its pending replies.
      latest.current += 1
      setChecking(false) // The old map's check no longer holds up edits.
      setSpec(target)
      // Attach to the current spec if it is still the same scene and has no recipes yet, so a
      // regenerate or size tweak while /api/recipes is in flight doesn't drop them.
      void suggested?.then(
        (recipes) =>
          mine === current.current &&
          recipes.length &&
          setSpec((s) =>
            s && sameScene(s, target) && !s.recipes?.length
              ? { ...s, recipes }
              : s,
          ),
      )
      if (fromSpec) {
        // Ahead of the interview's own report, so the Spec tab doesn't take the old spec as
        // changed in the interview.
        setApplied(target)
        setInterviewState((s) => ({ ...s, draft: target, spec: target }))
      }
      setSeed(nextSeed)
      setMap(result.map)
      if (turns) setChat(turns)
      setShown(null)
      setGeneration((n) => n + 1)
      setPast([])
      setFuture([])
      // A new map has no earlier map to go back to, so any hard-rule problem is listed here.
      // The generator keeps the hard rules unless the room is too full to join every door.
      setViolations(result.violations)
      setExplanations(result.explanations)
      setUndone(null)
      setValidateError(null)
      setScreen('editor')
    } catch (e) {
      if (mine !== current.current) return
      if (fromSpec) setSpecError(e)
      else setActionError(String(e))
    } finally {
      if (mine === current.current) setBusy(false)
    }
  }

  // Stable, since the interview reports again whenever this changes.
  const handleInterviewChange = useCallback(
    (state: InterviewState, pending: boolean) => {
      setInterviewState(state)
      setInterviewPending(pending)
    },
    [],
  )

  // From the interview. A map already made is replaced only once the user says so.
  function requestGenerate(nextSpec: MapSpec, turns: Turn[]) {
    if (busy) return
    if (map) setConfirming({ action: 'generate', spec: nextSpec, turns })
    else void handleGenerate(nextSpec, { turns })
  }

  // Asks first when there is a chat or a map to lose.
  function requestStartOver() {
    if (interviewState.turns.length > 0 || interviewPending || map)
      setConfirming({ action: 'start-over' })
    else startOver()
  }

  function startOver() {
    current.current += 1
    latest.current += 1 // Drops replies for the old map's edits.
    setChecking(false)
    setSession((n) => n + 1)
    setScreen('interview')
    setSpec(null)
    setMap(null)
    setSeed(null)
    setSeedOpen(false)
    setConfirming(null)
    setInterviewState(EMPTY_SESSION.interview)
    setInterviewPending(false)
    setApplied(null)
    setChat([])
    setShown(null)
    setViolations([])
    setExplanations([])
    setPast([])
    setFuture([])
    setUndone(null)
    setValidateError(null)
    setActionError(null)
    setSpecError(null)
    setBusy(false)
  }

  // The edit shows at once. If it breaks a hard rule the map didn't already break, it is
  // undone and the toast says why. A problem the map already had doesn't block edits.
  async function handleEdit(next: GameMap) {
    if (!spec || !map || busy || checking) return
    const before = map
    const request = (latest.current += 1)
    setChecking(true)
    setMap(next)
    setUndone(null)
    try {
      const result = await validate(spec, next)
      if (request !== latest.current) return
      const known = new Set(
        violations.filter((v) => v.blocking).map(sameProblem),
      )
      const broken = result.violations.findIndex(
        (v) => v.blocking && !known.has(sameProblem(v)),
      )
      if (broken !== -1) {
        // Back to the map before the edit, whose issues are still the ones shown.
        setMap(before)
        setUndone({
          text: result.explanations[broken].text,
          id: (undos.current += 1),
        })
      } else {
        setPast((steps) =>
          [...steps, { map: before, violations, explanations }].slice(
            -MAX_UNDO,
          ),
        )
        setFuture([])
        setViolations(result.violations)
        setExplanations(result.explanations)
        setShown(null) // The issue it pointed at may be gone.
      }
      setValidateError(null)
    } catch (e) {
      // An edit that can't be checked is undone too. Kept, it could break a hard rule that
      // later checks would take as new, and undo every edit after it.
      if (request !== latest.current) return
      setMap(before)
      setValidateError(`Edit undone, since it couldn't be checked. ${e}`)
    } finally {
      // A new map has already cleared it, and an edit on that map may be checking now.
      if (request === latest.current) setChecking(false)
    }
  }

  // Undo goes back to the map before the last kept edit, and Redo to the map the last Undo
  // went back from. Either keeps the map it leaves for the other. Their issues were found
  // then, so they aren't checked again. Both wait, like an edit, while an edit is checked or a
  // map is made.
  const idle = map !== null && !busy && !checking
  const canUndo = idle && past.length > 0
  const canRedo = idle && future.length > 0
  function step(
    from: Step[],
    setFrom: (steps: Step[]) => void,
    setTo: (add: (steps: Step[]) => Step[]) => void,
  ) {
    if (!map || !idle || from.length === 0) return
    const to = from[from.length - 1]
    setFrom(from.slice(0, -1))
    setTo((steps) => [...steps, { map, violations, explanations }])
    setMap(to.map)
    setViolations(to.violations)
    setExplanations(to.explanations)
    setShown(null)
    setUndone(null)
    setValidateError(null)
  }
  const undo = () => step(past, setPast, setFuture)
  const redo = () => step(future, setFuture, setPast)

  // On the editor, unless a field or a dialog has the keys: Ctrl+Z, or Cmd+Z on a Mac, undoes,
  // and Ctrl+Shift+Z, Cmd+Shift+Z, or Ctrl+Y redoes.
  useEffect(() => {
    if (screen !== 'editor' || confirming || seedOpen) return
    const key = (e: KeyboardEvent) => {
      if (e.altKey || typing(e.target)) return
      const name = e.key.toLowerCase()
      const mod = e.ctrlKey || e.metaKey
      const act =
        mod && name === 'z'
          ? e.shiftKey
            ? redo
            : undo
          : e.ctrlKey && !e.shiftKey && name === 'y'
            ? redo
            : null
      if (!act) return
      e.preventDefault()
      act()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })

  async function handleExport() {
    if (!map || !spec || checking) return
    setActionError(null)
    try {
      const url = URL.createObjectURL(await exportMap(spec, map))
      const a = document.createElement('a')
      a.href = url
      a.download = 'tilemuse-map.zip'
      a.click()
      // Some browsers, Safari among them, read the file after the click returns, so the URL
      // is freed a minute later instead of right away.
      setTimeout(() => URL.revokeObjectURL(url), REVOKE_AFTER_MS)
    } catch (e) {
      setActionError(String(e))
    }
  }

  return (
    <main className="app">
      <header className="topbar">
        <h1>TileMuse</h1>
        <nav className="steps" aria-label="Steps">
          <button
            aria-current={screen === 'interview' ? 'step' : undefined}
            onClick={() => setScreen('interview')}
          >
            1 · Interview
          </button>
          <button
            aria-current={screen === 'editor' ? 'step' : undefined}
            disabled={!map}
            onClick={() => setScreen('editor')}
          >
            2 · Edit
          </button>
        </nav>
        {screen === 'editor' && map && spec && (
          <div className="map-actions">
            <span className="seed">
              Seed{' '}
              <button
                className="seed-value"
                title="Change the seed to regenerate the map"
                aria-label={`Seed ${seed}. Change it to regenerate the map.`}
                onClick={() => setSeedOpen(true)}
                disabled={busy}
              >
                {seed}
              </button>
            </span>
            <button
              className="primary"
              onClick={handleExport}
              disabled={checking}
            >
              Export for Tiled
            </button>
          </div>
        )}
        <button className="start-over" onClick={requestStartOver}>
          Start over
        </button>
      </header>
      {actionError && <p role="alert">{actionError}</p>}
      {validateError && <p role="alert">{validateError}</p>}
      {/* Hidden, not unmounted, so going back keeps the chat and the draft. */}
      <div className="screen" hidden={screen !== 'interview'}>
        <Interview
          key={session}
          // Only the first interview picks up the saved chat. Start over begins an empty one.
          initial={session === 0 ? restored.interview : undefined}
          onChange={handleInterviewChange}
          onGenerate={requestGenerate}
          generating={busy}
          applied={applied}
        />
      </div>
      {map && spec && (
        <div className="screen editor-screen" hidden={screen !== 'editor'}>
          <SideRail
            label="Map details"
            tabs={[
              { name: 'Chat', content: <Transcript turns={chat} /> },
              {
                name: 'Spec',
                content: (
                  <SpecEditor
                    // Starts over only when a spec changes, so a new seed or suggested zones keep
                    // unapplied edits.
                    key={JSON.stringify([plainSpec(spec), pending])}
                    spec={spec}
                    pending={pending}
                    seed={seed ?? 0}
                    zoneKinds={zoneKinds}
                    objectKinds={objectKinds}
                    // A spec applied while an interview turn runs would be overwritten by its reply.
                    busy={busy || interviewPending}
                    error={specError}
                    onApply={(next) =>
                      setConfirming({ action: 'apply', spec: next })
                    }
                  />
                ),
              },
            ]}
          />
          <section className="workspace" aria-label="Map">
            <MapEditor
              key={generation}
              map={map}
              kit={spec.kit}
              onChange={handleEdit}
              onUndo={undo}
              canUndo={canUndo}
              onRedo={redo}
              canRedo={canRedo}
              onZoneKinds={setZoneKinds}
              onObjectKinds={setObjectKinds}
              recipes={spec.recipes}
              highlight={shown}
            />
            {undone && (
              <p
                key={undone.id}
                role="alert"
                className="toast fades"
                style={{ animationDelay: `${TOAST_MS - FADE_MS}ms` }}
              >
                <strong>Edit undone.</strong> {undone.text}
              </p>
            )}
          </section>
          <aside className="issues-panel">
            <ViolationList
              violations={violations}
              explanations={explanations}
              onShow={setShown}
            />
          </aside>
        </div>
      )}
      {confirming?.action === 'start-over' && (
        <ConfirmDialog
          title="Start over?"
          message="The chat, the spec, and the map are cleared. This can't be undone."
          confirm="Start over"
          onCancel={() => setConfirming(null)}
          onConfirm={startOver}
        />
      )}
      {confirming?.action === 'generate' && (
        <ConfirmDialog
          title="Replace the map?"
          message="A new map is made from the spec. Your edits to the old map will be lost."
          confirm="Replace map"
          onCancel={() => setConfirming(null)}
          onConfirm={() => {
            setConfirming(null)
            void handleGenerate(confirming.spec, { turns: confirming.turns })
          }}
        />
      )}
      {confirming?.action === 'apply' && (
        <ConfirmDialog
          title="Regenerate the map?"
          message="A new map is made from the changed spec with the same seed. Your edits to this map will be lost."
          confirm="Regenerate"
          onCancel={() => setConfirming(null)}
          onConfirm={() => {
            setConfirming(null)
            void handleGenerate(confirming.spec, {
              seed: seed ?? undefined,
              fromSpec: true,
            })
          }}
        />
      )}
      {seedOpen && spec && seed !== null && (
        <SeedDialog
          seed={seed}
          onCancel={() => setSeedOpen(false)}
          onRegenerate={(chosen) => {
            setSeedOpen(false)
            void handleGenerate(spec, { seed: chosen })
          }}
        />
      )}
    </main>
  )
}
