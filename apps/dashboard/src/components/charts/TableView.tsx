import clsx from 'clsx'
import { useState } from 'react'

// Every chart has a text alternative: a toggle that swaps the chart for a table of the
// same figures. The choice is remembered for the session, per chart.
export function useTableView(key: string): [boolean, (on: boolean) => void] {
  const storeKey = `njord-table-${key}`
  const [on, setOn] = useState(() => {
    try {
      return sessionStorage.getItem(storeKey) === '1'
    } catch {
      return false
    }
  })
  const set = (next: boolean) => {
    try {
      sessionStorage.setItem(storeKey, next ? '1' : '0')
    } catch {
      // nothing to remember it in
    }
    setOn(next)
  }
  return [on, set]
}

export function TableToggle({ on, onChange, className }: { on: boolean; onChange: (on: boolean) => void; className?: string }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={() => onChange(!on)}
      className={clsx('rounded-control px-1 text-sm font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent', className)}
    >
      View as table
    </button>
  )
}

export function DataTable({ caption, columns, rows, className }: { caption: string; columns: string[]; rows: string[][]; className?: string }) {
  return (
    <div className={clsx('overflow-x-auto', className)}>
      <table className="w-full text-left text-sm tabular-nums">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="text-muted">
            {columns.map((c, i) => (
              <th key={c} scope="col" className={clsx('py-1.5 pr-3 font-medium', i > 0 && 'text-right')}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r} className="border-t border-line">
              {row.map((cell, i) =>
                i === 0 ? (
                  <th key={i} scope="row" className="py-1.5 pr-3 font-normal text-ink">
                    {cell}
                  </th>
                ) : (
                  <td key={i} className="figure py-1.5 pr-3 text-right font-normal text-ink">
                    {cell}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
