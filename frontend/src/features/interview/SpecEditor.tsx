import { useState, type FormEvent, type ReactNode } from 'react'
import type { MapSpec, ObjectKind, ZoneKind } from '../../api/client'
import { fieldErrors, plain, specRows, summary, type Row } from './fields'
import './Interview.css'

type Rule = MapSpec['rules'][number]
type MinDistance = Extract<Rule, { type: 'min_distance' }>

// Every object kind, in the order the Add list offers them. `satisfies` fails typecheck if a
// kind is missing.
const KINDS = Object.keys({
  player_spawn: 0,
  chest: 0,
  key: 0,
  enemy: 0,
  npc: 0,
} satisfies Record<ObjectKind, 0>) as ObjectKind[]

type Shape = MapSpec['shape']
const SHAPES = Object.keys({ rect: 0, organic: 0 } satisfies Record<
  Shape,
  0
>) as Shape[]

type Decor = MapSpec['decor']
const DECORS = Object.keys({
  none: 0,
  sparse: 0,
  normal: 0,
  lush: 0,
} satisfies Record<Decor, 0>) as Decor[]

type Props = {
  // The spec the map was made from.
  spec: MapSpec
  // The interview's spec, when it has changed since: the tab starts with it, to apply.
  pending?: MapSpec | null
  // The seed the map is made again with.
  seed: number
  // The zone kinds the map's kit fills in, which Add zone offers.
  zoneKinds: ZoneKind[]
  // The object kinds the map's kit supports, which Add object offers.
  objectKinds?: ObjectKind[]
  busy: boolean
  // Why the last Apply failed, if it did.
  error: unknown
  onApply: (spec: MapSpec) => void
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
// The zones suggested for the scene aren't edited here, so they don't make a change.
const editable = (s: MapSpec) => ({ ...s, recipes: undefined })

// Shows the whole spec and edits its size, shape, decor, doors, objects, zones, and layout
// rules. The backend checks a change on Apply, when the map is made again from it with the
// same seed. A spec changed in the interview shows as changes to apply.
export default function SpecEditor({
  spec,
  pending = null,
  seed,
  zoneKinds,
  objectKinds,
  busy,
  error,
  onApply,
}: Props) {
  const [draft, setDraft] = useState(pending ?? spec)
  const errors = fieldErrors(error)
  // The fields the tab doesn't edit show as in the interview's spec table.
  const rows = specRows(draft, null)
  const changed = !same(editable(draft), editable(spec))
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
  // The kinds are the map's kit's, so a kit changed in the interview offers none until applied.
  const allowedObjects =
    draft.kit === spec.kit
      ? objectKinds && objectKinds.length > 0
        ? objectKinds
        : KINDS
      : []
  const ruleKinds =
    allowedObjects.length > 0 ? allowedObjects : objects.map((o) => o.kind)
  const unused = allowedObjects.filter(
    (k) => !objects.some((o) => o.kind === k),
  )
  const first = objects[0]?.kind ?? allowedObjects[0] ?? KINDS[0]
  const zones = draft.zones
  // The kinds are the map's kit's, so a kit changed in the interview offers none until applied.
  const unusedZones = (draft.kit === spec.kit ? zoneKinds : []).filter(
    (k) => !zones.some((z) => z.kind === k),
  )

  function addRule(type: Rule['type']) {
    if (type === 'max_density')
      setRules({ type: 'max_density', max: 0.2 }, distances)
    else
      setRules(density, [
        ...distances,
        { type: 'min_distance', a: first, b: first, tiles: 2 },
      ])
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    if (changed && !busy) onApply(draft)
  }

  return (
    // The backend checks every value, so the browser's checks don't block Apply.
    <form className="spec-editor" onSubmit={submit} noValidate>
      <p className="spec-summary">{summary(draft)}</p>
      {pending && (
        <p className="spec-pending">
          The interview changed the spec. Apply to make the map again with it.
        </p>
      )}
      <div className="spec-edit-fields">
        <ReadOnly
          label="Theme"
          rows={rows}
          changed={draft.theme !== spec.theme}
        />
        <ReadOnly label="Mood" rows={rows} changed={draft.mood !== spec.mood} />
        <ReadOnly
          label="Tile kit"
          rows={rows}
          changed={draft.kit !== spec.kit}
        />
        <Field
          label="Size"
          changed={draft.width !== spec.width || draft.height !== spec.height}
          errors={errors.size}
        >
          <div className="spec-line">
            <NumberInput
              label="Width"
              value={draft.width}
              onChange={(width) => set({ width })}
            />
            <span className="muted">×</span>
            <NumberInput
              label="Height"
              value={draft.height}
              onChange={(height) => set({ height })}
            />
            <span className="muted">tiles</span>
          </div>
        </Field>
        <Field
          label="Shape"
          changed={draft.shape !== spec.shape}
          errors={errors.shape}
        >
          <Choice
            label="Map shape"
            value={draft.shape}
            options={SHAPES}
            onChange={(shape) => set({ shape })}
          />
        </Field>
        <ReadOnly
          label="Boundary"
          rows={rows}
          changed={draft.boundary !== spec.boundary}
        />
        <Field
          label="Decor"
          changed={draft.decor !== spec.decor}
          errors={errors.decor}
        >
          <Choice
            label="Decor density"
            value={draft.decor}
            options={DECORS}
            onChange={(decor) => set({ decor })}
          />
        </Field>
        <Field
          label="Doors"
          changed={draft.doors !== spec.doors}
          errors={errors.doors}
        >
          <div className="spec-line">
            <NumberInput
              label="Number of doors"
              value={draft.doors}
              onChange={(doors) => set({ doors })}
            />
          </div>
        </Field>
        <Field
          label="Objects"
          stack
          changed={!same(draft.objects, spec.objects)}
          errors={errors.objects}
        >
          {objects.map((o, i) => (
            <div className="spec-line" key={o.kind}>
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
              <RemoveButton
                label={`Remove ${plain(o.kind)}`}
                onClick={() =>
                  set({ objects: objects.filter((_, j) => j !== i) })
                }
              />
            </div>
          ))}
          {unused.length > 0 && (
            <AddMenu
              label="Add an object"
              options={unused.map((k) => [k, plain(k)])}
              onAdd={(kind) =>
                set({
                  objects: [...objects, { kind: kind as ObjectKind, count: 1 }],
                })
              }
            />
          )}
        </Field>
        <Field
          label="Zones"
          stack
          changed={!same(draft.zones, spec.zones)}
          errors={errors.zones}
        >
          {zones.map((z, i) => (
            <div className="spec-line" key={z.kind}>
              <span className="spec-name">{plain(z.kind)}</span>
              <NumberInput
                label={`${plain(z.kind)} zone count`}
                value={z.count}
                onChange={(count) =>
                  set({
                    zones: zones.map((y, j) => (j === i ? { ...y, count } : y)),
                  })
                }
              />
              <RemoveButton
                label={`Remove ${plain(z.kind)} zone`}
                onClick={() => set({ zones: zones.filter((_, j) => j !== i) })}
              />
            </div>
          ))}
          {unusedZones.length > 0 && (
            <AddMenu
              label="Add a zone"
              options={unusedZones.map((k) => [k, plain(k)])}
              onAdd={(kind) =>
                set({ zones: [...zones, { kind: kind as ZoneKind, count: 1 }] })
              }
            />
          )}
        </Field>
        <Field
          label="Layout rules"
          stack
          changed={!same(draft.rules, spec.rules)}
          errors={errors.rules}
        >
          {density && (
            <div className="spec-rule">
              <div className="spec-line">
                At most
                <NumberInput
                  label="Max density, in percent"
                  // Exact, so what shows is what is sent, without float noise like
                  // 15.000000000000002.
                  value={Number((density.max * 100).toPrecision(12))}
                  onChange={(n) =>
                    setRules({ type: 'max_density', max: n / 100 }, distances)
                  }
                />
                % filled
              </div>
              <RemoveButton
                label="Remove max density"
                onClick={() => setRules(undefined, distances)}
              />
            </div>
          )}
          {distances.map((r, i) => (
            <div className="spec-rule" key={i}>
              <div className="spec-rule-lines">
                <div className="spec-line">
                  <KindSelect
                    label={`Rule ${i + 1} first kind`}
                    value={r.a}
                    kinds={ruleKinds}
                    onChange={(a) => setDistance(i, { a })}
                  />
                  ≥
                  <NumberInput
                    label={`Rule ${i + 1} tiles`}
                    value={r.tiles}
                    onChange={(tiles) => setDistance(i, { tiles })}
                  />
                  tiles
                </div>
                <div className="spec-line">
                  from
                  <KindSelect
                    label={`Rule ${i + 1} second kind`}
                    value={r.b}
                    kinds={ruleKinds}
                    onChange={(b) => setDistance(i, { b })}
                  />
                </div>
              </div>
              <RemoveButton
                label={`Remove rule ${i + 1}`}
                onClick={() =>
                  setRules(
                    density,
                    distances.filter((_, j) => j !== i),
                  )
                }
              />
            </div>
          ))}
          <AddMenu
            label="Add a rule"
            options={[
              ...(density ? [] : [['max_density', 'Max density']]),
              ['min_distance', 'Min distance'],
            ]}
            onAdd={(type) => addRule(type as Rule['type'])}
          />
        </Field>
      </div>
      <Errors list={errors.other} />
      <div className="spec-apply">
        <button type="submit" className="primary" disabled={!changed || busy}>
          Apply and regenerate
        </button>
        <p>
          Same seed, {seed}.{' '}
          <button
            type="button"
            className="link"
            disabled={!changed}
            onClick={() => setDraft(spec)}
          >
            Reset
          </button>
        </p>
      </div>
    </form>
  )
}

function ReadOnly({
  label,
  rows,
  changed,
}: {
  label: string
  rows: Row[]
  changed: boolean
}) {
  return (
    <div role="group" aria-label={label} className="spec-field">
      <span className="spec-label">
        {label}
        {changed && <Changed />}
      </span>
      <span className="spec-readonly">
        {rows.find((r) => r.label === label)?.value}
      </span>
    </div>
  )
}

// A spec field: its name, a dot once it's changed, its inputs, and the backend's errors on it.
// A list takes the full width, with its name above.
function Field({
  label,
  changed,
  errors,
  stack = false,
  children,
}: {
  label: string
  changed: boolean
  errors?: string[]
  stack?: boolean
  children: ReactNode
}) {
  const classes = ['spec-field', stack && 'stack', errors && 'bad']
  return (
    <div
      role="group"
      aria-label={label}
      className={classes.filter(Boolean).join(' ')}
    >
      <span className="spec-label">
        {label}
        {changed && <Changed />}
      </span>
      <div className="spec-value">
        {children}
        <Errors list={errors} />
      </div>
    </div>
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
      className="spec-input"
      aria-label={label}
      // Empty is NaN, sent as null, which the backend rejects with a message.
      value={Number.isNaN(value) ? '' : value}
      onChange={(e) =>
        onChange(e.target.value === '' ? NaN : Number(e.target.value))
      }
    />
  )
}

// One of a field's fixed values.
function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: T
  options: T[]
  onChange: (value: T) => void
}) {
  return (
    <div className="spec-line">
      <select
        className="spec-select"
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value as T)}
      >
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </div>
  )
}

function KindSelect({
  label,
  value,
  kinds,
  onChange,
}: {
  label: string
  value: ObjectKind
  kinds: ObjectKind[]
  onChange: (kind: ObjectKind) => void
}) {
  const options = kinds.includes(value) ? kinds : [...kinds, value]
  return (
    <select
      className="spec-select"
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value as ObjectKind)}
    >
      {options.map((k) => (
        <option key={k} value={k}>
          {plain(k)}
        </option>
      ))}
    </select>
  )
}

// A link-styled menu of things to add. Picking one adds it.
function AddMenu({
  label,
  options,
  onAdd,
}: {
  label: string
  options: string[][]
  onAdd: (value: string) => void
}) {
  return (
    <select
      className="spec-add"
      aria-label={label}
      value=""
      onChange={(e) => onAdd(e.target.value)}
    >
      <option value="" disabled>
        + {label.replace(/^Add an? /, 'Add ')}
      </option>
      {options.map(([value, name]) => (
        <option key={value} value={value}>
          {name}
        </option>
      ))}
    </select>
  )
}

function RemoveButton({
  label,
  onClick,
}: {
  label: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      className="spec-remove"
      aria-label={label}
      title={label}
      onClick={onClick}
    >
      ×
    </button>
  )
}

function Errors({ list }: { list?: string[] }) {
  return list?.map((msg) => (
    <p key={msg} className="spec-error" role="alert">
      {msg}
    </p>
  ))
}

const Changed = () => (
  <span className="spec-changed" role="img" aria-label="changed" />
)
