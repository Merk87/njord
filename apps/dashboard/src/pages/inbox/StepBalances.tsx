import clsx from 'clsx'
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, errorText } from '../../api/client'
import { Badge, Button, Card, EmptyState, ErrorState, ErrorText, Input, ROW, RowTable, SkeletonRows } from '../../components/ui'
import { isValidAmount } from '../../lib/amount'
import { monthName } from '../../lib/dates'
import { formatMinor, plainAmount } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import type { CheckinRow } from '../../types'
import { loadTyped, saveTyped } from './store'
import { plural } from './useStatements'

// Step 3: type the balances no file gives you, for the month end.
// Typed values are kept on this device for the month until they are saved.
export function StepBalances({ month, monthEnd, onSaved }: { month: string; monthEnd: string; onSaved: (saved: number) => void }) {
  const rows = useApi<CheckinRow[]>(`/checkin?as_of=${monthEnd}`)
  const [values, setValues] = useState<Record<number, string>>(() => loadTyped(month))
  const [error, setError] = useState<string | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  useEffect(() => setValues(loadTyped(month)), [month])
  const set = (next: Record<number, string>) => {
    setValues(next)
    saveTyped(month, next)
  }

  const list = useMemo(() => (Array.isArray(rows.data) ? rows.data : []), [rows.data])
  const missing = list.filter((r) => !r.recorded_for_date)
  const recorded = list.length - missing.length
  const filled = missing.filter((r) => (values[r.account_id] ?? '').trim() !== '')
  const lastMonth = (r: CheckinRow) => (r.last_as_of ? monthName(r.last_as_of) : '')
  const previous = missing.find((r) => r.last_as_of)?.last_as_of

  function sameForTheRest() {
    const next = { ...values }
    for (const r of missing) if (!(next[r.account_id] ?? '').trim() && r.last_minor !== null) next[r.account_id] = plainAmount(r.last_minor, r.currency)
    set(next)
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSaid(null)
    const bad = filled.find((r) => !isValidAmount(values[r.account_id], r.currency))
    if (bad) {
      setError(`Enter a valid ${bad.currency} amount for ${bad.name}`)
      return
    }
    setError(null)
    try {
      const res = await api.post<{ saved: number; unchanged: number }>('/checkin', {
        as_of: monthEnd,
        entries: filled.map((r) => ({ account_id: r.account_id, amount: values[r.account_id] })),
      })
      setSaid(`Saved ${plural(res.saved, 'balance')}${res.unchanged ? `, ${res.unchanged} already recorded` : ''}.`)
      set({})
      rows.reload()
      onSaved(res.saved)
    } catch (e) {
      setError(errorText(e))
    }
  }

  return (
    <Card title="Type the balances no file gives you" subtitle={list.length ? `${plural(recorded, 'balance')} in, ${missing.length} to type` : undefined}>
      <div aria-busy={rows.loading && !rows.data}>
        {rows.error && !rows.data && <ErrorState onRetry={rows.reload} />}
        {!rows.data && !rows.error && <SkeletonRows rows={5} />}
        {rows.data && list.length === 0 && <EmptyState action={{ label: 'Add an account', href: '/accounts' }}>No accounts yet.</EmptyState>}
        {rows.data && list.length > 0 && missing.length === 0 && (
          <p className="text-sm text-ink">
            <Badge tone="ok">Done</Badge> <span className="ml-2">Every account has a balance for {monthName(monthEnd)}.</span>
          </p>
        )}
        {missing.length > 0 && (
          <form onSubmit={submit} className="space-y-3">
            {/* The account and its last balance, then the field. The field is a cell, so a reason it
                gives takes the whole width under the row. */}
            <RowTable columns="grid-cols-[minmax(0,1fr)_10rem]" className="divide-y divide-line">
              {missing.map((r) => (
                <li key={r.account_id} className={clsx(ROW, 'items-center py-2.5')}>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-ink">{r.name}</p>
                    <p className="text-small text-muted">{r.last_minor === null ? 'No balance yet' : `${lastMonth(r)} ${formatMinor(r.last_minor, r.currency)}`}</p>
                  </div>
                  <Input
                    aria-label={`Balance for ${r.name}`}
                    kind="money"
                    currency={r.currency}
                    negative
                    className="w-40 text-right"
                    value={values[r.account_id] ?? ''}
                    onChange={(e) => set({ ...values, [r.account_id]: e.target.value })}
                    placeholder={r.last_minor === null ? '' : formatMinor(r.last_minor, r.currency)}
                  />
                </li>
              ))}
            </RowTable>
            <p className="text-small text-muted">Blank rows are skipped. Debts are typed as what you owe.</p>
            {error && <ErrorText>{error}</ErrorText>}
            <div className="flex flex-wrap items-center justify-between gap-2">
              {previous && filled.length < missing.length ? (
                <Button type="button" variant="ghost" onClick={sameForTheRest}>
                  Same as {monthName(previous)} for the rest
                </Button>
              ) : (
                <span />
              )}
              <Button type="submit" disabled={filled.length === 0}>{`Save ${plural(filled.length, 'balance')}`}</Button>
            </div>
          </form>
        )}
        {said && (
          <p role="status" className="mt-2 text-sm text-ok">
            {said}
          </p>
        )}
      </div>
    </Card>
  )
}
