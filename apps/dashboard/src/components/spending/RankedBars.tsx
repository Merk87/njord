import { formatMinor } from '../../lib/money'
import { ROW, RowTable } from '../ui/RowTable'

export interface RankedRow {
  name: string
  minor: number
  hint?: string
}

// Ranked horizontal bars on one baseline, one colour: the quickest way to compare parts.
// The number sits at the end of each row, so nothing depends on hovering.
export default function RankedBars({ label, rows, currency, colour }: { label: string; rows: RankedRow[]; currency: string; colour: string }) {
  const top = Math.max(1, ...rows.map((r) => r.minor))
  return (
    <RowTable label={label} columns="grid-cols-[minmax(0,1fr)_auto]" className="gap-y-2.5 text-sm">
      {rows.map((r) => (
        <li key={r.name} title={r.hint} className={`${ROW} items-baseline`}>
          <span className="min-w-0 truncate text-ink">{r.name}</span>
          <span className="text-right tabular-nums text-ink">{formatMinor(r.minor, currency)}</span>
          <div className="col-span-full mt-1 h-1.5 rounded-full bg-surface-2">
            <div className="h-1.5 rounded-full" style={{ width: `${Math.max(2, Math.round((r.minor * 100) / top))}%`, background: colour }} />
          </div>
          {r.hint && <p className="col-span-full mt-0.5 text-label text-muted">{r.hint}</p>}
        </li>
      ))}
    </RowTable>
  )
}
