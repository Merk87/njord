import clsx from 'clsx'
import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { fieldAttrs, numberProblem, restrictEvent } from '../../lib/inputs'
import type { Kind, Opts } from '../../lib/inputs'
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from 'react'

export function Button({
  variant = 'primary',
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'strong' | 'ghost' | 'danger' | 'danger-strong' }) {
  return (
    <button
      {...props}
      className={clsx(
        'inline-flex items-center justify-center rounded-control px-3.5 py-2 text-sm font-semibold transition-colors duration-150 ease-corriente',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50',
        variant === 'primary' && 'bg-accent text-page hover:opacity-90',
        variant === 'strong' && 'bg-ink text-page hover:opacity-90',
        variant === 'ghost' && 'border border-line bg-surface text-ink hover:bg-surface-2',
        variant === 'danger' && 'border border-danger text-danger hover:bg-surface-2',
        variant === 'danger-strong' && 'bg-danger text-page hover:opacity-90', // filled: the one destructive button of a confirm dialog
        className,
      )}
    />
  )
}

// A tile of the bento grid: one subject, a sentence-case heading, its content. `Tile` is the same component.
export function Card({
  title,
  subtitle,
  action,
  children,
  className,
}: {
  title?: string
  subtitle?: ReactNode
  action?: ReactNode
  children: ReactNode
  className?: string
}) {
  const id = useId()
  return (
    <section aria-labelledby={title ? id : undefined} className={clsx('min-w-0 rounded-tile-compact bg-surface p-tile-compact shadow-tile medium:rounded-tile medium:px-6 medium:py-5.5', className)}>
      {(title || action) && (
        <header className="mb-3 flex items-baseline justify-between gap-2">
          {title && (
            <h2 id={id} className="text-heading font-semibold text-ink">
              {title}
              {subtitle && <span className="ml-2 text-small font-normal text-muted">{subtitle}</span>}
            </h2>
          )}
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

type Tone = 'neutral' | 'ok' | 'warn' | 'danger' | 'info'
const tones: Record<Tone, string> = {
  neutral: 'border-line text-muted',
  ok: 'border-ok text-ok',
  warn: 'border-warn text-warn',
  danger: 'border-danger text-danger',
  info: 'border-accent text-accent',
}
export function Badge({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={clsx('inline-block rounded-full border px-2 py-0.5 text-label font-semibold', tones[tone])}>{children}</span>
}

const field = 'rounded-control border bg-surface px-2.5 py-1.5 text-sm text-ink focus-visible:outline-2 focus-visible:outline-accent'
// Fields fill their container unless the caller sets an explicit width (w-*).
const widthOf = (className?: string) => (className?.split(' ').some((c) => c.startsWith('w-')) ? undefined : 'w-full')
type RestrictProps = { kind?: Kind } & Opts
// With `kind`, the field admits only the characters that kind allows (see lib/inputs.ts): typing and
// pasting drop the rest, and the keyboard and length attributes are set to match. A number that
// could be misread stays as typed: once the person leaves the field (or a form tries to send it)
// the field says why underneath, and until then the browser will not submit its form.
export function Input({ kind, currency, negative, digits, maxLength, onChange, onBlur, onInvalid, ...props }: InputHTMLAttributes<HTMLInputElement> & RestrictProps) {
  const opts: Opts = { currency, negative, digits, maxLength }
  const attrs = kind ? fieldAttrs(kind, opts) : { maxLength }
  const ref = useRef<HTMLInputElement>(null)
  const reasonId = useId()
  // What an uncontrolled field holds; a controlled one is read from `value`.
  const [typed, setTyped] = useState(typeof props.defaultValue === 'string' ? props.defaultValue : '')
  const [left, setLeft] = useState(false)
  const text = typeof props.value === 'string' ? props.value : typed
  const problem = kind ? numberProblem(kind, text, opts) : null
  const shown = left && problem !== null
  useEffect(() => ref.current?.setCustomValidity(problem ?? ''), [problem])
  const input = (
    <input
      ref={ref}
      {...attrs}
      {...props}
      aria-invalid={shown ? true : props['aria-invalid']}
      aria-describedby={shown ? clsx(reasonId, props['aria-describedby']) : props['aria-describedby']}
      onChange={
        kind
          ? (e) => {
              setTyped(restrictEvent(kind, opts, e))
              onChange?.(e)
            }
          : onChange
      }
      onBlur={(e) => {
        setLeft(true)
        onBlur?.(e)
      }}
      onInvalid={(e) => {
        setLeft(true)
        onInvalid?.(e)
      }}
      className={clsx(field, shown ? 'border-danger' : 'border-line', widthOf(props.className), props.className)}
    />
  )
  if (!kind) return input
  return (
    <>
      {input}
      {shown && (
        // In a wrapping flex row it drops below the row (basis-full); in a RowTable row, where the
        // field is a cell, it takes a line of its own under the row (col-span-full).
        <span id={reasonId} role="alert" className="order-last col-span-full mt-1 block basis-full text-label text-danger">
          {problem}
        </span>
      )}
    </>
  )
}
export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={clsx(field, 'border-line', widthOf(props.className), props.className)} />
}
export function Label({ text, children }: { text: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block text-muted">{text}</span>
      {children}
    </label>
  )
}
export function ErrorText({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="text-sm text-danger">
      {children}
    </p>
  )
}

// Destructive actions need a second, deliberate click.
export function ConfirmDelete({ label, onConfirm }: { label: string; onConfirm: () => void }) {
  const [confirming, setConfirming] = useState(false)
  if (!confirming) {
    return (
      <Button variant="ghost" aria-label={label} onClick={() => setConfirming(true)}>
        Delete
      </Button>
    )
  }
  return (
    <span className="inline-flex gap-1">
      <Button variant="danger" onClick={() => { setConfirming(false); onConfirm() }}>Confirm delete</Button>
      <Button variant="ghost" onClick={() => setConfirming(false)}>Cancel</Button>
    </span>
  )
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

// A dialog over the page: it takes focus, keeps Tab inside, closes with Escape, the close button
// or a click on the backdrop, and gives focus back to whatever opened it.
export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const id = useId()
  const box = useRef<HTMLDivElement>(null)
  const opener = useRef<Element | null>(document.activeElement)
  useEffect(() => {
    const from = opener.current as HTMLElement | null
    box.current?.focus()
    return () => from?.focus?.()
  }, [])
  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Escape') {
      e.stopPropagation()
      onClose()
      return
    }
    if (e.key !== 'Tab' || !box.current) return
    const items = [...box.current.querySelectorAll<HTMLElement>(FOCUSABLE)]
    if (items.length === 0) {
      e.preventDefault()
      return
    }
    const first = items[0]
    const last = items[items.length - 1]
    if (e.shiftKey && (document.activeElement === first || document.activeElement === box.current)) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault()
      first.focus()
    }
  }
  return createPortal(
    <div data-testid="modal-backdrop" className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-scrim p-4 medium:p-10" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        tabIndex={-1}
        onKeyDown={onKeyDown}
        className={clsx('w-full rounded-tile bg-surface p-6 shadow-float outline-none', wide ? 'max-w-4xl' : 'max-w-2xl')}
      >
        <header className="mb-4 flex items-center justify-between gap-3">
          <h2 id={id} className="text-title font-semibold text-ink">{title}</h2>
          <Button variant="ghost" onClick={onClose}>Close</Button>
        </header>
        {children}
      </div>
    </div>,
    document.body,
  )
}

export { SegmentedControl } from './SegmentedControl'
export type { SegmentOption } from './SegmentedControl'
export { MainNav, TabBar } from './nav'
export type { LinkComponent, LinkProps, NavItem, TabItem } from './nav'
export { AskBar } from './AskBar'
export { Logo } from './Logo'
export { Tabs } from './Tabs'
export type { TabSpec } from './Tabs'
export { Toggle } from './Toggle'
export { Stepper } from './Stepper'
export type { Step, StepState } from './Stepper'
export { Trail } from './Trail'
export type { TrailItem } from './Trail'
export { PeriodBar } from './PeriodBar'
export type { PeriodMode } from './PeriodBar'
export { PersonSwitch } from './PersonSwitch'
export { AttentionBanner } from './AttentionBanner'
export { MoneyRow } from './MoneyRow'
export { ROW, RowTable } from './RowTable'
export { OwnerDots } from './OwnerDots'
export type { OwnerShare } from './OwnerDots'
export { Meter } from './Meter'
export { RingProgress } from './RingProgress'
export { Skeleton, SkeletonRows, EmptyState, ErrorState } from './states'
export { PersonMark, memberBg, indexOf as personIndex, initial } from './people'
export type { Person } from './people'
