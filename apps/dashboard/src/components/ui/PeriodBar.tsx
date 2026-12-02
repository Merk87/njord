import clsx from 'clsx'
import { SegmentedControl } from './SegmentedControl'

export type PeriodMode = 'month' | 'year'
const MODES = [
  { value: 'month', label: 'Month' },
  { value: 'year', label: 'Last 12 months' },
] as const

const Chevron = ({ left }: { left?: boolean }) => (
  <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d={left ? 'm10 3.5-4.5 4.5 4.5 4.5' : 'm6 3.5 4.5 4.5L6 12.5'} />
  </svg>
)

// A month at a time: previous, the month, next (off at the newest month), and optionally the
// switch between one month and the last twelve.
export function PeriodBar({
  label,
  onPrevious,
  onNext,
  canPrevious = true,
  canNext = true,
  mode,
  onMode,
  className,
}: {
  label: string
  onPrevious: () => void
  onNext: () => void
  canPrevious?: boolean
  canNext?: boolean
  mode?: PeriodMode
  onMode?: (mode: PeriodMode) => void
  className?: string
}) {
  const arrow =
    'grid size-11 place-items-center rounded-full text-ink hover:bg-surface-2 disabled:cursor-not-allowed disabled:text-muted disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent medium:size-9'
  return (
    <div className={clsx('flex flex-wrap items-center gap-2', className)}>
      <div className="flex items-center gap-1">
        <button type="button" aria-label="Previous month" className={arrow} onClick={onPrevious} disabled={!canPrevious}>
          <Chevron left />
        </button>
        <span className="min-w-32 text-center text-sm font-semibold text-ink" aria-live="polite">{label}</span>
        <button type="button" aria-label="Next month" className={arrow} onClick={onNext} disabled={!canNext}>
          <Chevron />
        </button>
      </div>
      {mode && onMode && <SegmentedControl label="Period" options={MODES} value={mode} onChange={onMode} />}
    </div>
  )
}
