import type { ReactNode } from 'react'

// A figure with its label and a short hint. Proportional figures: these are single numbers, not columns.
export function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: 'ok' | 'danger' }) {
  const colour = tone === 'ok' ? 'text-ok' : tone === 'danger' ? 'text-danger' : 'text-ink'
  return (
    <div className="rounded-control bg-surface-2 px-3 py-2.5">
      <p className="text-small text-muted">{label}</p>
      <p className={`figure mt-0.5 text-xl leading-tight ${colour}`}>{value}</p>
      {hint && <p className="mt-0.5 text-label leading-snug text-muted">{hint}</p>}
    </div>
  )
}

// Tiles fill the row and wrap as the space allows, so a card with fewer figures does not leave holes.
export function StatGrid({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(11.5rem,1fr))] ${className}`}>{children}</div>
}
