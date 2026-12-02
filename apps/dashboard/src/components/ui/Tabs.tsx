import clsx from 'clsx'
import { useId, useRef, type KeyboardEvent, type ReactNode } from 'react'

export interface TabSpec<T extends string> {
  id: T
  label: string
  count?: number
}

// WAI-ARIA tabs: one tab stop, arrows move and select (wrapping), Home and End jump.
export function Tabs<T extends string>({
  label,
  tabs,
  value,
  onChange,
  children,
  className,
}: {
  label: string
  tabs: readonly TabSpec<T>[]
  value: T
  onChange: (id: T) => void
  children: (id: T) => ReactNode
  className?: string
}) {
  const base = useId()
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const index = Math.max(0, tabs.findIndex((t) => t.id === value))
  const current = tabs[index]?.id ?? value

  function onKeyDown(e: KeyboardEvent) {
    const last = tabs.length - 1
    const to =
      e.key === 'ArrowRight' ? (index === last ? 0 : index + 1)
      : e.key === 'ArrowLeft' ? (index === 0 ? last : index - 1)
      : e.key === 'Home' ? 0
      : e.key === 'End' ? last
      : null
    if (to === null) return
    e.preventDefault()
    onChange(tabs[to].id)
    refs.current[to]?.focus()
  }

  return (
    <div className={className}>
      <div role="tablist" aria-label={label} onKeyDown={onKeyDown} className="flex gap-1 overflow-x-auto border-b border-line">
        {tabs.map((t, i) => {
          const on = t.id === current
          return (
            <button
              key={t.id}
              ref={(el) => {
                refs.current[i] = el
              }}
              id={`${base}-tab-${t.id}`}
              type="button"
              role="tab"
              aria-selected={on}
              aria-controls={`${base}-panel`}
              tabIndex={on ? 0 : -1}
              aria-label={t.count ? `${t.label}, ${t.count}` : undefined}
              onClick={() => onChange(t.id)}
              className={clsx(
                '-mb-px inline-flex min-h-11 shrink-0 items-center gap-1.5 border-b-2 px-3 text-sm whitespace-nowrap transition-colors duration-150 ease-corriente',
                'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent',
                on ? 'border-ink font-semibold text-ink' : 'border-transparent text-muted hover:text-ink',
              )}
            >
              {t.label}
              {t.count ? (
                <span aria-hidden="true" className="rounded-full bg-surface-2 px-1.5 text-label font-semibold text-ink">
                  {t.count}
                </span>
              ) : null}
            </button>
          )
        })}
      </div>
      <div id={`${base}-panel`} role="tabpanel" aria-labelledby={`${base}-tab-${current}`} tabIndex={0} className="pt-4 focus-visible:outline-2 focus-visible:outline-accent">
        {children(current)}
      </div>
    </div>
  )
}
