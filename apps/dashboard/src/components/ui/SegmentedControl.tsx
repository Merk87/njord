import clsx from 'clsx'

export type SegmentOption<T extends string> = T | { value: T; label: string; disabled?: boolean }

// A row of pills that switches a view or period. Use for 2 to 4 options.
export function SegmentedControl<T extends string>({
  label,
  options,
  value,
  onChange,
  className,
}: {
  label: string
  options: readonly SegmentOption<T>[]
  value: T
  onChange: (value: T) => void
  className?: string
}) {
  return (
    <div role="group" aria-label={label} className={clsx('flex gap-1 overflow-x-auto', className)}>
      {options.map((o) => {
        const v = typeof o === 'string' ? o : o.value
        const text = typeof o === 'string' ? o : o.label
        const off = typeof o === 'string' ? false : (o.disabled ?? false)
        const on = v === value
        return (
          <button
            key={v}
            type="button"
            aria-pressed={on}
            disabled={off}
            onClick={() => onChange(v)}
            className={clsx(
              'min-h-11 shrink-0 rounded-full px-3 py-1.5 text-sm whitespace-nowrap transition-colors duration-150 ease-corriente medium:min-h-0',
              'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent',
              on ? 'bg-ink font-semibold text-page' : 'bg-surface-2 text-ink hover:bg-line',
              'disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-surface-2',
            )}
          >
            {text}
          </button>
        )
      })}
    </div>
  )
}
