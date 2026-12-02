import { formatMinor } from '../../lib/money'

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
    <ul aria-label={label} className="space-y-2.5 text-sm">
      {rows.map((r) => (
        <li key={r.name} title={r.hint}>
          <div className="flex items-baseline justify-between gap-3">
            <span className="min-w-0 truncate text-ink">{r.name}</span>
            <span className="shrink-0 tabular-nums text-ink">{formatMinor(r.minor, currency)}</span>
          </div>
          <div className="mt-1 h-1.5 rounded-full bg-surface-2">
            <div className="h-1.5 rounded-full" style={{ width: `${Math.max(2, Math.round((r.minor * 100) / top))}%`, background: colour }} />
          </div>
          {r.hint && <p className="mt-0.5 text-label text-muted">{r.hint}</p>}
        </li>
      ))}
    </ul>
  )
}
