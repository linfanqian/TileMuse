import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type { MapSpec } from '../../api/client'
import SpecEditor from './SpecEditor'

const SPEC: MapSpec = {
  theme: 'library',
  mood: 'quiet',
  kit: 'dungeon',
  width: 20,
  height: 14,
  shape: 'rect',
  boundary: 'wall',
  decor: 'none',
  doors: 2,
  objects: [
    { kind: 'player_spawn', count: 1 },
    { kind: 'enemy', count: 2 },
  ],
  zones: [],
  rules: [
    { type: 'max_density', max: 0.2 },
    { type: 'min_distance', a: 'enemy', b: 'player_spawn', tiles: 5 },
  ],
  recipes: [],
}

function editor(error: unknown = null, pending: MapSpec | null = null) {
  const onApply = vi.fn()
  render(
    <SpecEditor
      spec={SPEC}
      pending={pending}
      seed={7}
      zoneKinds={['library', 'shrine']}
      busy={false}
      error={error}
      onApply={onApply}
    />,
  )
  return onApply
}

const change = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })

test('Apply sends the edited size, doors, objects, and rules', () => {
  const onApply = editor()
  const apply = screen.getByRole('button', { name: 'Apply and regenerate' })
  expect(apply).toHaveProperty('disabled', true)
  change('Width', '24')
  change('Number of doors', '3')
  change('enemy count', '4')
  fireEvent.click(screen.getByRole('button', { name: 'Remove player spawn' }))
  change('Add an object', 'chest')
  change('Max density, in percent', '15')
  change('Rule 1 tiles', '6')
  change('Rule 1 second kind', 'chest')
  change('Add a rule', 'min_distance')
  fireEvent.click(apply)
  expect(onApply).toHaveBeenCalledWith({
    ...SPEC,
    width: 24,
    doors: 3,
    objects: [
      { kind: 'enemy', count: 4 },
      { kind: 'chest', count: 1 },
    ],
    rules: [
      { type: 'max_density', max: 0.15 },
      { type: 'min_distance', a: 'enemy', b: 'chest', tiles: 6 },
      { type: 'min_distance', a: 'enemy', b: 'enemy', tiles: 2 },
    ],
  })
})

test('rules can be removed and added back, and Reset undoes every change', () => {
  const onApply = editor()
  fireEvent.click(screen.getByRole('button', { name: 'Remove max density' }))
  fireEvent.click(screen.getByRole('button', { name: 'Remove rule 1' }))
  fireEvent.click(screen.getByRole('button', { name: 'Apply and regenerate' }))
  expect(onApply).toHaveBeenLastCalledWith({ ...SPEC, rules: [] })
  change('Add a rule', 'max_density')
  fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
  expect(screen.getByLabelText('Max density, in percent')).toHaveProperty(
    'value',
    '20',
  )
  expect(
    screen.getByRole('button', { name: 'Apply and regenerate' }),
  ).toHaveProperty('disabled', true)
})

test('an empty number is sent for the backend to reject', () => {
  const onApply = editor()
  change('Height', '')
  fireEvent.click(screen.getByRole('button', { name: 'Apply and regenerate' }))
  expect(onApply.mock.lastCall![0].height).toBeNaN()
})

test('each error shows in its field', () => {
  editor(
    Object.assign(new Error('422'), {
      detail: [
        { loc: ['body', 'spec', 'height'], msg: 'Too short' },
        { loc: ['body', 'spec'], msg: 'Unknown kind', ctx: { field: 'rules' } },
      ],
    }),
  )
  const size = screen.getByRole('group', { name: 'Size' })
  expect(size.textContent).toContain('Too short')
  const rules = screen.getByRole('group', { name: 'Layout rules' })
  expect(rules.textContent).toContain('Unknown kind')
})

test('the density shows exactly what is sent', () => {
  const rules = [{ type: 'max_density' as const, max: 0.2499 }]
  render(
    <SpecEditor
      spec={{ ...SPEC, rules }}
      seed={7}
      zoneKinds={['library', 'shrine']}
      busy={false}
      error={null}
      onApply={vi.fn()}
    />,
  )
  expect(screen.getByLabelText('Max density, in percent')).toHaveProperty(
    'value',
    '24.99',
  )
})

test('the fields the tab does not edit show as text', () => {
  editor()
  for (const [label, value] of [
    ['Theme', 'library'],
    ['Mood', 'quiet'],
    ['Tile kit', 'dungeon'],
    ['Boundary', 'wall'],
  ]) {
    const field = screen.getByRole('group', { name: label })
    expect(field.textContent).toContain(value)
    expect(field.querySelector('input, select')).toBeNull()
  }
})

test('Apply sends the edited shape, decor, and zones, adding only the kinds the kit fills in', () => {
  const onApply = editor()
  change('Map shape', 'organic')
  change('Decor density', 'lush')
  const add = screen.getByLabelText('Add a zone')
  expect(
    Array.from(add.querySelectorAll('option:not([disabled])')).map(
      (o) => o.textContent,
    ),
  ).toEqual(['library', 'shrine'])
  change('Add a zone', 'shrine')
  change('shrine zone count', '2')
  change('Add a zone', 'library')
  fireEvent.click(screen.getByRole('button', { name: 'Remove library zone' }))
  fireEvent.click(screen.getByRole('button', { name: 'Apply and regenerate' }))
  expect(onApply).toHaveBeenCalledWith({
    ...SPEC,
    shape: 'organic',
    decor: 'lush',
    zones: [{ kind: 'shrine', count: 2 }],
  })
})

test("the interview's changed spec shows as changes to apply, and Reset goes back to the map's", () => {
  const pending = { ...SPEC, theme: 'crypt', doors: 3 }
  const onApply = editor(null, pending)
  screen.getByText(/The interview changed the spec/)
  const dot = (label: string) =>
    screen.getByRole('group', { name: label }).querySelector('.spec-changed')
  expect(dot('Theme')).not.toBeNull()
  expect(dot('Doors')).not.toBeNull()
  expect(dot('Mood')).toBeNull()
  expect(
    (screen.getByLabelText('Number of doors') as HTMLInputElement).value,
  ).toBe('3')

  fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
  expect(
    (screen.getByLabelText('Number of doors') as HTMLInputElement).value,
  ).toBe('2')
  expect(dot('Theme')).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: 'Apply and regenerate' }))
  expect(onApply).not.toHaveBeenCalled()
})

test('a kit changed in the interview offers no zones or objects of the old kit', () => {
  editor(null, { ...SPEC, kit: 'town' })
  expect(screen.queryByLabelText('Add a zone')).toBeNull()
  expect(screen.queryByLabelText('Add an object')).toBeNull()
})

test('zones suggested after the tab opened are no change to apply', () => {
  const props = {
    pending: null,
    seed: 7,
    zoneKinds: [],
    busy: false,
    error: null,
    onApply: vi.fn(),
  }
  const { rerender } = render(<SpecEditor spec={SPEC} {...props} />)
  const forge = {
    name: 'forge',
    about: 'a smithy',
    size: [5, 4] as [number, number],
    mark: 'anvil' as const,
    pieces: [],
  }
  rerender(<SpecEditor spec={{ ...SPEC, recipes: [forge] }} {...props} />)
  expect(
    screen.getByRole('button', { name: 'Apply and regenerate' }),
  ).toHaveProperty('disabled', true)
  expect(screen.getByRole('button', { name: 'Reset' })).toHaveProperty(
    'disabled',
    true,
  )
})
