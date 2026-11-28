import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import ConfirmDialog from './ConfirmDialog'

function open() {
  const onConfirm = vi.fn()
  const onCancel = vi.fn()
  render(
    <ConfirmDialog
      title="Start over?"
      message="Everything is cleared."
      confirm="Start over"
      onConfirm={onConfirm}
      onCancel={onCancel}
    />,
  )
  return { onConfirm, onCancel, dialog: screen.getByRole('alertdialog') }
}

test('cancel has the focus, so Enter does not throw work away', () => {
  open()
  expect(document.activeElement).toBe(
    screen.getByRole('button', { name: 'Cancel' }),
  )
})

test('the confirm button goes ahead', () => {
  const { onConfirm, onCancel } = open()
  fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
  expect(onConfirm).toHaveBeenCalledOnce()
  expect(onCancel).not.toHaveBeenCalled()
})

test('Escape cancels', () => {
  const { onCancel, dialog } = open()
  fireEvent.keyDown(dialog, { key: 'Escape' })
  expect(onCancel).toHaveBeenCalledOnce()
})

test('a click outside cancels, but a drag from inside does not', () => {
  const { onCancel, dialog } = open()
  const backdrop = dialog.parentElement!
  fireEvent.mouseDown(dialog)
  fireEvent.click(backdrop)
  expect(onCancel).not.toHaveBeenCalled()
  fireEvent.mouseDown(backdrop)
  fireEvent.click(backdrop)
  expect(onCancel).toHaveBeenCalledOnce()
})
