import { useState } from 'react'
import { api, ApiError } from '../../api/client'
import { formatMinor } from '../../lib/money'
import type { CategoryRules, CategorySuggestions } from '../../types'
import { Badge, Button, ErrorText, Input } from '../ui'

const SHOWN = 25
const fail = (e: unknown) => (e instanceof ApiError ? e.message : 'Could not reach the server')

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
      setError(fail(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section aria-label="Payees you named" className="mt-6 border-t border-line pt-4">
      <h3 className="text-sm font-semibold text-ink">Payees you named</h3>
      <p className="text-xs text-muted">Change a category here and the payments it gave move with it. A category you set on one payment by hand stays as it is.</p>
      {error && <ErrorText>{error}</ErrorText>}
      <datalist id="named-category-choices">{categories.map((c) => <option key={c} value={c} />)}</datalist>
      <ul className="mt-3 divide-y divide-line text-sm">
        {rules.map((r) => (
          <li key={r.payee} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <span className="min-w-40 flex-1 truncate text-ink">{r.payee}</span>
            <span className="w-44 text-xs text-muted tabular-nums">{`${r.count} payment${r.count === 1 ? '' : 's'} · ${formatMinor(r.total_minor, currency)}`}</span>
            <Input aria-label={`Category for ${r.payee}`} list="named-category-choices" kind="text" className="w-44" maxLength={80} value={values[r.payee] ?? ''} onChange={(e) => setValues({ ...values, [r.payee]: e.target.value })} />
            <Button variant="ghost" disabled={busy || !(values[r.payee] ?? '').trim() || (values[r.payee] ?? '').trim() === r.category} onClick={() => void change(r.payee)}>Apply</Button>
          </li>
        ))}
      </ul>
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
  const guessed = rows.filter((r) => r.suggestion && (values[key(r)] ?? '').trim())

  async function run(call: () => Promise<{ updated: number }>, note: (updated: number) => string, category?: string) {
    setError(null)
    setBusy(true)
    try {
      const done = await call()
      onChanged(note(done.updated), category)
    } catch (e) {
      setError(fail(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section id="categorise" aria-label="Needs a category" className="mt-6 border-t border-line pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">Needs a category</h3>
          <p className="text-xs text-muted">Name a payee once and every payment to it, past and future, gets that category. Your own transfers are not listed. Use “Own transfer” for your own money moving in a way Njord cannot pair (a card cash-out through PayPal, say): it is left out of income and spending.</p>
        </div>
        {guessed.length > 0 && (
          <Button disabled={busy} onClick={() => void run(() => api.put<{ updated: number }>('/categories/rules/bulk', { rules: guessed.map((r) => ({ payee: r.payee, category: values[key(r)].trim() })) }), (n) => `${guessed.length} suggestion${guessed.length === 1 ? '' : 's'} applied to ${n} payment${n === 1 ? '' : 's'}.`)}>
            {`Apply ${guessed.length} suggestion${guessed.length === 1 ? '' : 's'}`}
          </Button>
        )}
      </div>
      {error && <ErrorText>{error}</ErrorText>}
      <datalist id="category-choices">{suggestions.categories.map((c) => <option key={c} value={c} />)}</datalist>
      <ul className="mt-3 divide-y divide-line text-sm">
        {rows.map((r) => (
          <li key={key(r)} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <span className="min-w-40 flex-1 truncate text-ink">{r.payee}</span>
            {r.direction === 'in' && <Badge tone="ok">income</Badge>}
            <span className="w-44 text-xs text-muted tabular-nums">{`${r.count} payment${r.count === 1 ? '' : 's'} · ${formatMinor(r.total_minor, currency)}`}</span>
            <Input
              aria-label={`Category for ${r.payee}`}
              list="category-choices"
              kind="text"
              className="w-44"
              maxLength={80}
              value={values[key(r)] ?? ''}
              onChange={(e) => setValues({ ...values, [key(r)]: e.target.value })}
            />
            <Button variant="ghost" disabled={busy || !(values[key(r)] ?? '').trim()} onClick={() => void run(() => api.put<{ updated: number }>('/categories/rules', { payee: r.payee, category: values[key(r)].trim() }), (n) => `${values[key(r)].trim()} applied to ${n} payment${n === 1 ? '' : 's'} from ${r.payee}.`, values[key(r)].trim())}>Apply</Button>
          </li>
        ))}
      </ul>
      {suggestions.payees.length > SHOWN && <p className="mt-2 text-xs text-muted">{`${suggestions.payees.length - SHOWN} smaller payees are not shown; they appear as these are named.`}</p>}
    </section>
  )
}
