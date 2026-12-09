import { useState, type FormEvent } from 'react'
import type { MapSpec, ObjectKind } from '../../api/client'
import { fieldErrors, plain, summary } from './fields'
import './Interview.css'

type Rule = MapSpec['rules'][number]
type MinDistance = Extract<Rule, { type: 'min_distance' }>

// Every object kind, in the order the Add list offers them. `satisfies` fails typecheck if a
// kind is missing.
const KINDS = Object.keys({
  player_spawn: 0,
  guard: 0,
  cover: 0,
  chest: 0,
  key: 0,
  light: 0,
} satisfies Record<ObjectKind, 0>) as ObjectKind[]

type Props = {
  spec: MapSpec
  busy: boolean
  // Why the last Apply failed, if it did.
  error: unknown
  onApply: (spec: MapSpec) => void
}

// Edits the spec's size, doors, objects, and layout rules. The backend checks a change on
// Apply, when the map is made again from it.
export default function SpecEditor({ spec, busy, error, onApply }: Props) {
  const [draft, setDraft] = useState(spec)
  const errors = fieldErrors(error)
  const changed = JSON.stringify(draft) !== JSON.stringify(spec)
  const set = (change: Partial<MapSpec>) =>
    setDraft((d) => ({ ...d, ...change }))

  const density = draft.rules.find((r) => r.type === 'max_density')
  const distances = draft.rules.filter(
    (r): r is MinDistance => r.type === 'min_distance',
  )
  const setRules = (maxDensity: Rule | undefined, pairs: MinDistance[]) =>
    set({ rules: [...(maxDensity ? [maxDensity] : []), ...pairs] })
  const setDistance = (i: number, change: Partial<MinDistance>) =>
    setRules(
      density,
      distances.map((r, j) => (j === i ? { ...r, ...change } : r)),
    )

  const objects = draft.objects
  const unused = KINDS.filter((k) => !objects.some((o) => o.kind === k))
  const first = objects[0]?.kind ?? KINDS[0]

  function submit(e: FormEvent) {
    e.preventDefault()
    if (changed && !busy) onApply(draft)
  }

  return (
    // The backend checks every value, so the browser's checks don't block Apply.
    <form className="spec-editor" onSubmit={submit} noValidate>
      <p className="spec-summary">{summary(draft)}</p>
      <fieldset>
        <legend>Size</legend>
        <div className="spec-row">
          <NumberInput
            label="Width"
            value={draft.width}
            onChange={(width) => set({ width })}
          />
          ×
          <NumberInput
            label="Height"
            value={draft.height}
            onChange={(height) => set({ height })}
          />
        </div>
        <Errors list={errors.size} />
      </fieldset>
      <fieldset>
        <legend>Doors</legend>
        <NumberInput
          label="Doors"
          value={draft.doors}
          onChange={(doors) => set({ doors })}
        />
        <Errors list={errors.doors} />
      </fieldset>
      <fieldset>
        <legend>Objects</legend>
        {objects.map((o, i) => (
          <div className="spec-row" key={o.kind}>
            <span className="spec-name">{plain(o.kind)}</span>
            <NumberInput
              label={`${plain(o.kind)} count`}
              value={o.count}
              onChange={(count) =>
                set({
                  objects: objects.map((p, j) =>
                    j === i ? { ...p, count } : p,
                  ),
                })
              }
            />
            <button
              type="button"
              aria-label={`Remove ${plain(o.kind)}`}
              onClick={() =>
                set({ objects: objects.filter((_, j) => j !== i) })
              }
            >
              Remove
            </button>
          </div>
        ))}
        {unused.length > 0 && (
          <select
            aria-label="Add an object"
            value=""
            onChange={(e) =>
              set({
                objects: [
                  ...objects,
                  { kind: e.target.value as ObjectKind, count: 1 },
                ],
              })
            }
          >
            <option value="" disabled>
              Add an object…
            </option>
            {unused.map((k) => (
              <option key={k} value={k}>
                {plain(k)}
              </option>
            ))}
          </select>
        )}
        <Errors list={errors.objects} />
      </fieldset>
      <fieldset>
        <legend>Layout rules</legend>
        {density ? (
          <div className="spec-row">
            <span className="spec-name">At most</span>
            <NumberInput
              label="Max density, in percent"
              // Exact, so what shows is what is sent, without float noise like 15.000000000000002.
              value={Number((density.max * 100).toPrecision(12))}
              onChange={(n) =>
                setRules({ type: 'max_density', max: n / 100 }, distances)
              }
            />
            % filled
            <button
              type="button"
              aria-label="Remove max density"
              onClick={() => setRules(undefined, distances)}
            >
              Remove
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={() =>
              setRules({ type: 'max_density', max: 0.2 }, distances)
            }
          >
            Add max density
          </button>
        )}
        {distances.map((r, i) => (
          <div className="spec-row" key={i}>
            <KindSelect
              label={`Rule ${i + 1} first kind`}
              value={r.a}
              onChange={(a) => setDistance(i, { a })}
            />
            <NumberInput
              label={`Rule ${i + 1} tiles`}
              value={r.tiles}
              onChange={(tiles) => setDistance(i, { tiles })}
            />
            tiles from
            <KindSelect
              label={`Rule ${i + 1} second kind`}
              value={r.b}
              onChange={(b) => setDistance(i, { b })}
            />
            <button
              type="button"
              aria-label={`Remove rule ${i + 1}`}
              onClick={() =>
                setRules(
                  density,
                  distances.filter((_, j) => j !== i),
                )
              }
            >
              Remove
            </button>
          </div>
        ))}
        <button
          type="button"
          onClick={() =>
            setRules(density, [
              ...distances,
              { type: 'min_distance', a: first, b: first, tiles: 2 },
            ])
          }
        >
          Add min distance
        </button>
        <Errors list={errors.rules} />
      </fieldset>
      <Errors list={errors.other} />
      <div className="spec-actions">
        <button
          type="button"
          disabled={!changed}
          onClick={() => setDraft(spec)}
        >
          Reset
        </button>
        <button type="submit" className="primary" disabled={!changed || busy}>
          Apply
        </button>
      </div>
    </form>
  )
}

function NumberInput({
  label,
  value,
  onChange,
}: {
  label: string
  value: number
  onChange: (value: number) => void
}) {
  return (
    <input
      type="number"
      aria-label={label}
      // Empty is NaN, sent as null, which the backend rejects with a message.
      value={Number.isNaN(value) ? '' : value}
      onChange={(e) =>
        onChange(e.target.value === '' ? NaN : Number(e.target.value))
      }
    />
  )
}

function KindSelect({
  label,
  value,
  onChange,
}: {
  label: string
  value: ObjectKind
  onChange: (kind: ObjectKind) => void
}) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value as ObjectKind)}
    >
      {KINDS.map((k) => (
        <option key={k} value={k}>
          {plain(k)}
        </option>
      ))}
    </select>
  )
}

function Errors({ list }: { list?: string[] }) {
  return list?.map((msg) => (
    <p key={msg} className="error" role="alert">
      {msg}
    </p>
  ))
}
