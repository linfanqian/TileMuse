import { useRef } from 'react'

type Props = {
  title: string
  message: string
  // The label of the button that goes ahead, like "Start over".
  confirm: string
  onConfirm: () => void
  onCancel: () => void
}

// Asks before an action that throws work away. Cancel has the focus, so Enter doesn't lose it.
export default function ConfirmDialog({
  title,
  message,
  confirm,
  onConfirm,
  onCancel,
}: Props) {
  // Where the last press began. A drag from inside that ends outside isn't a click outside.
  const pressedOutside = useRef(false)

  return (
    <div
      className="dialog-backdrop"
      onMouseDown={(e) =>
        (pressedOutside.current = e.target === e.currentTarget)
      }
      onClick={(e) => {
        if (pressedOutside.current && e.target === e.currentTarget) onCancel()
      }}
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        aria-describedby="confirm-dialog-message"
        className="dialog"
        onKeyDown={(e) => e.key === 'Escape' && onCancel()}
      >
        <h2 id="confirm-dialog-title">{title}</h2>
        <p id="confirm-dialog-message">{message}</p>
        <div className="dialog-actions">
          <button type="button" autoFocus onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className="primary" onClick={onConfirm}>
            {confirm}
          </button>
        </div>
      </div>
    </div>
  )
}
