import clsx from 'clsx'

const pct = (n: number, max: number) => (max <= 0 ? 0 : Math.min(100, Math.max(0, (n / max) * 100)))

// A horizontal bar for an amount against a maximum, with an optional tick for the usual amount.
export function Meter({
  label,
  value,
  max,
  usual,
  valueText,
  fillClassName = 'bg-accent',
  className,
}: {
  label: string
  value: number
  max: number
  usual?: number | null
  valueText?: string
  fillClassName?: string
  className?: string
}) {
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={value}
      aria-valuetext={valueText}
      className={clsx('relative h-2 rounded-full bg-surface-2', className)}
    >
      <div data-testid="meter-fill" className={clsx('h-full rounded-full', fillClassName)} style={{ width: `${pct(value, max)}%` }} />
      {usual !== undefined && usual !== null && (
        <span data-testid="usual-tick" aria-hidden="true" className="absolute -top-1 h-4 w-0.5 -translate-x-1/2 rounded-full bg-ink" style={{ left: `${pct(usual, max)}%` }} />
      )}
    </div>
  )
}
