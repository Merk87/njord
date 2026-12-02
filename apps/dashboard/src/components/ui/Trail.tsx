import clsx from 'clsx'
import { formatWhole } from '../../lib/money'

export interface TrailItem {
  id: string
  label: string
  value_minor: number
}

// Where you are in a drill-down, each level with its total. Earlier levels are buttons that go
// back to them; the last one is where you are.
export function Trail({
  items,
  currency,
  onSelect,
  className,
}: {
  items: readonly TrailItem[]
  currency: string
  onSelect: (id: string) => void
  className?: string
}) {
  const chip = 'inline-flex min-h-11 medium:min-h-8 items-center gap-1.5 rounded-full px-2.5 py-1 text-[13px] whitespace-nowrap'
  return (
    <nav aria-label="Trail" className={className}>
      <ol className="flex flex-wrap items-center gap-1">
        {items.map((item, i) => {
          const last = i === items.length - 1
          const value = <span className={clsx('figure font-semibold', last ? 'text-page/80' : 'text-muted')}>{formatWhole(item.value_minor, currency)}</span>
          return (
            <li key={item.id || 'all'} className="flex items-center gap-1">
              {i > 0 && <span aria-hidden="true" className="text-muted">›</span>}
              {last ? (
                <span aria-current="page" className={clsx(chip, 'bg-ink font-semibold text-page')}>
                  {item.label} {value}
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => onSelect(item.id)}
                  className={clsx(chip, 'bg-surface-2 text-ink hover:bg-line focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent')}
                >
                  {item.label} {value}
                </button>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
