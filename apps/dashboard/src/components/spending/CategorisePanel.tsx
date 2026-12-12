import clsx from 'clsx'
import { useState } from 'react'
import { api, errorText } from '../../api/client'
import { formatMinor } from '../../lib/money'
import type { CategoryRules, CategorySuggestions } from '../../types'
import { Badge, Button, ErrorText, Input, ROW, RowTable } from '../ui'

const SHOWN = 25

// Both lists of payees: the payee, its payments and total, the category field, Apply. A wide box
// has them on one line; otherwise the field and Apply go on a second line, and in a narrow box the
// payments and total get a line of their own too.
const PAYEE_COLUMNS = 'grid-cols-[minmax(0,1fr)_auto] @2xl:grid-cols-[minmax(0,1fr)_11rem_11rem_auto]'
const PAYEE_ROW = `${ROW} items-center gap-y-1 py-2`
const OWN_LINE_WHEN_NARROW = 'col-span-full @md:col-span-1'

// One answer per payee: every payment to it, now and in later imports, gets that category.
export function NamedPayees({ rules, categories, currency, onChanged }: { rules: CategoryRules['rules']; categories: string[]; currency: string; onChanged: (note: string, category?: string) => void }) {
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(rules.map((r) => [r.payee, r.category])))
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (rules.length === 0) return null
  async function change(payee: string) {
    const category = (values[payee] ?? '').trim()
    setError(null)
    setBusy(true)
    try {
      const done = await api.put<{ updated: number }>('/categories/rules', { payee, category })
      onChanged(`${category} applied to ${done.updated} payment${done.updated === 1 ? '' : 's'} from ${payee}.`, category)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section aria-label="Payees you named" className="mt-6 border-t border-line pt-4">
      <h3 className="text-sm font-semibold text-ink">Payees you named</h3>
      <p className="text-label text-muted">Change a category here and the payments it gave move with it. A category you set on one payment by hand stays as it is.</p>
      {error && <ErrorText>{error}</ErrorText>}
      <datalist id="named-category-choices">{categories.map((c) => <option key={c} value={c} />)}</datalist>
      <RowTable columns={PAYEE_COLUMNS} className="mt-3 divide-y divide-line text-sm">
        {rules.map((r) => (
          <li key={r.payee} className={PAYEE_ROW}>
            <span className={clsx('min-w-0 truncate text-ink', OWN_LINE_WHEN_NARROW)}>{r.payee}</span>
            <span className={clsx('text-label text-muted tabular-nums', OWN_LINE_WHEN_NARROW)}>{`${r.count} payment${r.count === 1 ? '' : 's'} · ${formatMinor(r.total_minor, currency)}`}</span>
            <Input aria-label={`Category for ${r.payee}`} list="named-category-choices" kind="text" maxLength={80} value={values[r.payee] ?? ''} onChange={(e) => setValues({ ...values, [r.payee]: e.target.value })} />
            <Button variant="ghost" disabled={busy || !(values[r.payee] ?? '').trim() || (values[r.payee] ?? '').trim() === r.category} onClick={() => void change(r.payee)}>Apply</Button>
          </li>
        ))}
      </RowTable>
    </section>
  )
}

export default function CategorisePanel({ suggestions, currency, onChanged }: { suggestions: CategorySuggestions; currency: string; onChanged: (note: string, category?: string) => void }) {
  const rows = suggestions.payees.slice(0, SHOWN)
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(rows.map((r) => [`${r.direction}:${r.payee}`, r.suggestion ?? ''])))
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (rows.length === 0) return null
  const key = (r: (typeof rows)[number]) => `${r.direction}:${r.payee}`
  // Every payee with a category in its box, suggested or typed by hand.
  const filled = rows.filter((r) => (values[key(r)] ?? '').trim())
  const plural = (n: number) => `${n} categor${n === 1 ? 'y' : 'ies'}`

  async function run(call: () => Promise<{ updated: number }>, note: (updated: number) => string, category?: string) {
    setError(null)
    setBusy(true)
    try {
      const done = await call()
      onChanged(note(done.updated), category)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section id="categorise" aria-label="Needs a category" className="mt-6 border-t border-line pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">Needs a category</h3>
          <p className="text-label text-muted">Name a payee once and every payment to it, past and future, gets that category. Your own transfers are not listed. Use “Own transfer” for your own money moving in a way Njord cannot pair (a card cash-out through PayPal, say): it is left out of income and spending.</p>
        </div>
        {filled.length > 0 && (
          <Button disabled={busy} onClick={() => void run(() => api.put<{ updated: number }>('/categories/rules/bulk', { rules: filled.map((r) => ({ payee: r.payee, category: values[key(r)].trim() })) }), (n) => `${plural(filled.length)} applied to ${n} payment${n === 1 ? '' : 's'}.`)}>
            {`Apply ${plural(filled.length)}`}
          </Button>
        )}
      </div>
      {error && <ErrorText>{error}</ErrorText>}
      <datalist id="category-choices">{suggestions.categories.map((c) => <option key={c} value={c} />)}</datalist>
      <RowTable columns={PAYEE_COLUMNS} className="mt-3 divide-y divide-line text-sm">
        {rows.map((r) => (
          <li key={key(r)} className={PAYEE_ROW}>
            {/* Income is marked in the payee's own cell, so the columns after it stay put. */}
            <span className={clsx('flex min-w-0 items-center gap-2', OWN_LINE_WHEN_NARROW)}>
              <span className="min-w-0 truncate text-ink">{r.payee}</span>
              {r.direction === 'in' && <Badge tone="ok">income</Badge>}
            </span>
            <span className={clsx('text-label text-muted tabular-nums', OWN_LINE_WHEN_NARROW)}>{`${r.count} payment${r.count === 1 ? '' : 's'} · ${formatMinor(r.total_minor, currency)}`}</span>
            <Input
              aria-label={`Category for ${r.payee}`}
              list="category-choices"
              kind="text"
              maxLength={80}
              value={values[key(r)] ?? ''}
              onChange={(e) => setValues({ ...values, [key(r)]: e.target.value })}
            />
            <Button variant="ghost" disabled={busy || !(values[key(r)] ?? '').trim()} onClick={() => void run(() => api.put<{ updated: number }>('/categories/rules', { payee: r.payee, category: values[key(r)].trim() }), (n) => `${values[key(r)].trim()} applied to ${n} payment${n === 1 ? '' : 's'} from ${r.payee}.`, values[key(r)].trim())}>Apply</Button>
          </li>
        ))}
      </RowTable>
      {suggestions.payees.length > SHOWN && <p className="mt-2 text-label text-muted">{`${suggestions.payees.length - SHOWN} smaller payees are not shown; they appear as these are named.`}</p>}
    </section>
  )
}
