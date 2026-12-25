import clsx from 'clsx'
import type { ReactNode } from 'react'
import { dayMonthLong } from '../../lib/dates'
import type { AmountMapping, DateOrder, ImportMapping } from '../../types'
import { Select } from '../ui'

export type Shape = 'signed' | 'inout' | 'direction'
export const shapeOf = (a: AmountMapping): Shape => ('signed' in a ? 'signed' : 'money_in' in a ? 'inout' : 'direction')

// The fields the guess was unsure of, by the names the server uses, grouped by the row they belong to.
export const CHECKS = {
  date: ['date', 'date_order'],
  description: ['description'],
  amount: ['amount', 'signed', 'money_in', 'money_out', 'value'],
  direction: ['direction', 'out_words'],
  balance: ['balance'],
  decimal: ['decimal'],
  currency: ['currency'],
} as const
export type Row = keyof typeof CHECKS

// Words that usually mean money out or in, so a fix is only suggested for the ones that might be out.
export const OUT_WORD = /^(debit|dr|d|out|withdrawal|payment|purchase)$/i
export const IN_WORD = /^(credit|cr|c|in|deposit|receipt|income)$/i

export const orderText: Record<DateOrder, string> = { dmy: 'Day/month', mdy: 'Month/day', ymd: 'Year first' }
export const LABEL = 'medium:grid-cols-[6.5rem_1fr]'

// "1 to 7 December", "30 November to 7 December": a span of dates, as it would read.
export function span(first: string, last: string): string {
  const [a, b] = [dayMonthLong(first), dayMonthLong(last)]
  const [dayA, ...monthA] = a.split(' ')
  return monthA.join(' ') === b.split(' ').slice(1).join(' ') ? `${dayA} to ${b}` : `${a} to ${b}`
}

export const listed = (words: string[]) => (words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}`)

export function Warn({ id, children = 'Check this' }: { id: string; children?: ReactNode }) {
  return (
    <p id={id} className="mt-1 flex items-center gap-1 text-small font-semibold text-warn">
      <svg aria-hidden="true" viewBox="0 0 20 20" className="size-3.5 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M10 3l8 14H2zM10 8v4M10 14.5v.01" />
      </svg>
      {children}
    </p>
  )
}

// A labelled row: the field's name beside what goes in it. The hint and the warning sit outside the
// label, joined to the field with aria-describedby.
export function FieldRow({ id, label, optional, hint, warn, warnText, children }: { id: string; label: string; optional?: boolean; hint?: ReactNode; warn?: boolean; warnText?: string; children: (describedBy: string | undefined, ring: string) => ReactNode }) {
  const described = [hint ? `${id}-hint` : null, warn ? `${id}-check` : null].filter(Boolean).join(' ') || undefined
  return (
    <div className={clsx('grid gap-1 medium:gap-3', LABEL)}>
      <div className="pt-1.5 text-sm">
        <label htmlFor={id} className="text-ink">
          {label}
        </label>
        {optional && <span className="block text-small text-muted">Optional</span>}
      </div>
      <div className="min-w-0">
        {children(described, warn ? 'ring-2 ring-warn' : '')}
        {warn && <Warn id={`${id}-check`}>{warnText}</Warn>}
        {hint && (
          <p id={`${id}-hint`} className="mt-1 text-small text-muted">
            {hint}
          </p>
        )}
      </div>
    </div>
  )
}

export function ColumnSelect({ id, value, header, none, onChange, describedBy, className, label }: { id?: string; value: string | null; header: string[]; none?: string; onChange: (v: string | null) => void; describedBy?: string; className?: string; label?: string }) {
  return (
    <Select id={id} aria-label={label} aria-describedby={describedBy} className={className} value={value ?? ''} onChange={(e) => onChange(e.target.value === '' ? null : e.target.value)}>
      <option value="">{none ?? 'Choose a column'}</option>
      {header.map((h, i) => (
        <option key={i} value={h}>
          {h}
        </option>
      ))}
    </Select>
  )
}

// The amount in another shape, keeping the columns it can: what was money in is the signed column, and so on.
export function reshape(shape: Shape, mapping: ImportMapping, header: string[], words: string[]): AmountMapping {
  const a = mapping.amount
  const used = new Set<string | null>([mapping.date, ...mapping.description, mapping.balance])
  const free = header.filter((h) => !used.has(h))
  const first = 'signed' in a ? a.signed : 'money_in' in a ? a.money_in : a.value
  const second = 'money_out' in a ? a.money_out : 'direction' in a ? a.direction : null
  const pick = (keep: string | null | undefined, n: number) => keep ?? free[n] ?? header[n] ?? ''
  if (shape === 'signed') return { signed: pick(first, 0), flip: false }
  if (shape === 'inout') return { money_in: pick(first, 0), money_out: pick(second, 1) }
  return { value: pick(first, 0), direction: pick(second, 1), out_words: words.filter((w) => OUT_WORD.test(w)) }
}

