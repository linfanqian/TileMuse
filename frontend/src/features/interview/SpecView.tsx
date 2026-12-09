import type { MapSpec } from '../../api/client'
import { specRows, summary } from './fields'
import './Interview.css'

type Shape = MapSpec['shape']

const SHAPES: { value: Shape; label: string }[] = [
  { value: 'rect', label: 'Rectangle' },
  { value: 'organic', label: 'Irregular' },
]

type Props = {
  spec: MapSpec
  // Remakes the map with another shape. Without it, the shape is read-only too.
  onShape?: (shape: Shape) => void
  disabled?: boolean
}

// The spec a map was made from. Same summary and rows as the interview's panel, and only the
// shape can change.
export default function SpecView({ spec, onShape, disabled }: Props) {
  return (
    <div className="spec-view">
      <p className="spec-summary">{summary(spec)}</p>
      <table className="spec-fields">
        <tbody>
          {specRows(spec, null).map((row) => (
            <tr key={row.label}>
              <th scope="row">{row.label}</th>
              <td>
                {row.label === 'Shape' && onShape ? (
                  <select
                    aria-label="Shape"
                    value={spec.shape}
                    disabled={disabled}
                    onChange={(e) => onShape(e.target.value as Shape)}
                  >
                    {SHAPES.map((s) => (
                      <option key={s.value} value={s.value}>
                        {s.label}
                      </option>
                    ))}
                  </select>
                ) : (
                  row.value
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
