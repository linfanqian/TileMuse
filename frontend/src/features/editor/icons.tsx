import type { ReactNode } from 'react'

// Line icons from Lucide (ISC license), drawn in the text color.
function LineIcon({ children }: { children: ReactNode }) {
  return (
    <svg
      className="line-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {children}
    </svg>
  )
}

// Lucide `mouse-pointer-2`.
export const PointerIcon = () => (
  <LineIcon>
    <path d="M4.037 4.688a.495.495 0 0 1 .651-.651l16 6.5a.5.5 0 0 1-.063.947l-6.124 1.58a2 2 0 0 0-1.438 1.435l-1.579 6.126a.5.5 0 0 1-.947.063z" />
  </LineIcon>
)

// Lucide `eraser`.
export const EraserIcon = () => (
  <LineIcon>
    <path d="m7 21-4.3-4.3c-1-1-1-2.5 0-3.4l9.6-9.6c1-1 2.5-1 3.4 0l5.6 5.6c1 1 1 2.5 0 3.4L13 21" />
    <path d="M22 21H7" />
    <path d="m5 11 9 9" />
  </LineIcon>
)

// Lucide `armchair`.
export const ArmchairIcon = () => (
  <LineIcon>
    <path d="M19 9V6a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v3" />
    <path d="M3 16a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-5a2 2 0 0 0-4 0v1.5a.5.5 0 0 1-.5.5h-9a.5.5 0 0 1-.5-.5V11a2 2 0 0 0-4 0z" />
    <path d="M5 18v2" />
    <path d="M19 18v2" />
  </LineIcon>
)

// Lucide `undo-2`.
export const UndoIcon = () => (
  <LineIcon>
    <path d="M9 14 4 9l5-5" />
    <path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5a5.5 5.5 0 0 1-5.5 5.5H11" />
  </LineIcon>
)

// Lucide `redo-2`.
export const RedoIcon = () => (
  <LineIcon>
    <path d="m15 14 5-5-5-5" />
    <path d="M20 9H9.5A5.5 5.5 0 0 0 4 14.5A5.5 5.5 0 0 0 9.5 20H13" />
  </LineIcon>
)

// Lucide `ungroup`.
export const UngroupIcon = () => (
  <LineIcon>
    <rect width="8" height="6" x="5" y="4" rx="1" />
    <rect width="8" height="6" x="11" y="14" rx="1" />
  </LineIcon>
)

// Lucide `expand`.
export const GrowIcon = () => (
  <LineIcon>
    <path d="m15 15 6 6" />
    <path d="m15 9 6-6" />
    <path d="M21 16v5h-5" />
    <path d="M21 8V3h-5" />
    <path d="M3 16v5h5" />
    <path d="m3 21 6-6" />
    <path d="M3 8V3h5" />
    <path d="M9 9 3 3" />
  </LineIcon>
)

// Lucide `shrink`.
export const ShrinkIcon = () => (
  <LineIcon>
    <path d="m15 15 6 6m-6-6v4.8m0-4.8h4.8" />
    <path d="M9 19.8V15m0 0H4.2M9 15l-6 6" />
    <path d="M15 4.2V9m0 0h4.8M15 9l6-6" />
    <path d="M9 4.2V9m0 0H4.2M9 9 3 3" />
  </LineIcon>
)
