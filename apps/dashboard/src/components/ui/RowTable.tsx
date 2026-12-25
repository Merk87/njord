import clsx from 'clsx'
import type { ReactNode } from 'react'

// A list whose rows share columns. The list is the grid and every row is a subgrid of it, so a
// cell sits in the same column on every row however long its text is: columns are sized once,
// for the whole list, never row by row. The list is also a container, so `columns` and the cells
// can change with the box the list is in (`@xl:`, `@3xl:`), not with the screen.
//
// `columns` is the grid template, e.g. 'grid-cols-[2.25rem_minmax(0,1fr)_8rem]'. A cell that is
// hidden at some width must be dropped from the template at that same width, or its track stays.
// Give lists that sit one under another the same fixed tracks and they line up with each other too.
export function RowTable({ columns, label, className, children }: { columns: string; label?: string; className?: string; children: ReactNode }) {
  return (
    <div className="@container">
      <ul aria-label={label} className={clsx('grid gap-x-3', columns, className)}>
        {children}
      </ul>
    </div>
  )
}

// For each row of a RowTable (the <li>), and for a link or button that fills the row.
export const ROW = 'col-span-full grid grid-cols-subgrid'
