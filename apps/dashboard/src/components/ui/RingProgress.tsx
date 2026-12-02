import clsx from 'clsx'

// A small ring that says "4/7", read aloud as "4 of 7 accounts up to date".
export function RingProgress({ done, total, label, className }: { done: number; total: number; label: string; className?: string }) {
  const r = 26
  const c = 2 * Math.PI * r
  const share = total > 0 ? Math.min(1, done / total) : 0
  return (
    <span role="img" aria-label={`${done} of ${total} ${label}`} className={clsx('relative inline-grid size-16 shrink-0 place-items-center', className)}>
      <svg aria-hidden="true" viewBox="0 0 64 64" className="absolute inset-0 -rotate-90">
        <circle cx="32" cy="32" r={r} fill="none" strokeWidth="7" className="stroke-surface-2" />
        <circle cx="32" cy="32" r={r} fill="none" strokeWidth="7" strokeLinecap="round" className="stroke-accent" strokeDasharray={`${c * share} ${c}`} />
      </svg>
      <span aria-hidden="true" className="figure text-sm text-ink">
        {done}/{total}
      </span>
    </span>
  )
}
