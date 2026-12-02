import clsx from 'clsx'
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { indexOf, memberBg, type Person } from './people'

type View = 'household' | `member:${number}`

// Whose money the page shows: the household, or one person (their own accounts and their share of
// joint ones). Segmented on wider screens; a chip with a menu on compact ones.
export function PersonSwitch({
  members,
  value,
  onChange,
  variant = 'segmented',
  className,
}: {
  members: readonly Person[]
  value: View
  onChange: (view: View) => void
  variant?: 'segmented' | 'chip'
  className?: string
}) {
  const people = [...members].sort((a, b) => a.id - b.id)
  const options: { value: View; label: string; index: number | null }[] = [
    { value: 'household', label: 'Household', index: null },
    ...people.map((m) => ({ value: `member:${m.id}` as View, label: m.name, index: indexOf(people, m.id) })),
  ]
  const square = (index: number | null) =>
    index === null ? <span aria-hidden="true" className="size-2.5 rounded-[3px] bg-ink" /> : <span aria-hidden="true" className={clsx('size-2.5 rounded-[3px]', memberBg(index))} />

  if (variant === 'chip') return <Chip options={options} value={value} onChange={onChange} square={square} className={className} />

  return (
    <div role="group" aria-label="Whose money" className={clsx('inline-flex gap-0.5 rounded-full bg-surface p-1 shadow-tile', className)}>
      {options.map((o) => {
        const on = o.value === value
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(o.value)}
            className={clsx(
              'inline-flex min-h-11 items-center gap-1.5 rounded-full px-3 py-1.5 text-sm whitespace-nowrap transition-colors duration-150 ease-corriente medium:min-h-0',
              'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent',
              on ? 'bg-surface-2 font-semibold text-ink' : 'text-ink hover:bg-surface-2',
            )}
          >
            {o.index !== null && square(o.index)}
            {o.label}
          </button>
        )
      })}
    </div>
  )
}

function Chip({
  options,
  value,
  onChange,
  square,
  className,
}: {
  options: { value: View; label: string; index: number | null }[]
  value: View
  onChange: (view: View) => void
  square: (index: number | null) => React.ReactNode
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const chip = useRef<HTMLButtonElement>(null)
  const items = useRef<(HTMLButtonElement | null)[]>([])
  const box = useRef<HTMLDivElement>(null)
  const current = options.find((o) => o.value === value) ?? options[0]

  useEffect(() => {
    if (!open) return
    const i = Math.max(0, options.findIndex((o) => o.value === value))
    items.current[i]?.focus()
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
    // only when the menu opens: focus goes to the chosen item once
  }, [open])

  function close() {
    setOpen(false)
    chip.current?.focus()
  }
  function onKeyDown(e: KeyboardEvent) {
    const i = items.current.findIndex((el) => el === document.activeElement)
    if (e.key === 'Escape') {
      e.preventDefault()
      close()
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const n = options.length
      items.current[(i + (e.key === 'ArrowDown' ? 1 : -1) + n) % n]?.focus()
    } else if (e.key === 'Tab') {
      setOpen(false)
    }
  }

  return (
    <div ref={box} className={clsx('relative inline-block', className)}>
      <button
        ref={chip}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={`Whose money: ${current.label}`}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex min-h-11 items-center gap-2 rounded-full bg-surface-2 px-3 text-sm text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        {square(current.index)}
        {current.label}
      </button>
      {open && (
        <div id={id} role="menu" aria-label="Whose money" onKeyDown={onKeyDown} className="absolute right-0 z-40 mt-1 min-w-44 rounded-control bg-surface p-1 shadow-float">
          {options.map((o, i) => (
            <button
              key={o.value}
              ref={(el) => {
                items.current[i] = el
              }}
              type="button"
              role="menuitemradio"
              aria-checked={o.value === value}
              onClick={() => {
                onChange(o.value)
                close()
              }}
              className={clsx(
                'flex min-h-11 w-full items-center gap-2 rounded-control px-3 text-left text-sm text-ink hover:bg-surface-2 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent',
                o.value === value && 'font-semibold',
              )}
            >
              {square(o.index)}
              {o.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
