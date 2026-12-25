import clsx from 'clsx'
import { useEffect, useRef, useState } from 'react'
import { api, errorText } from '../../api/client'
import { RouterLink } from '../../components/shell/RouterLink'
import { Button, ErrorText, Modal, ROW, RowTable, Select } from '../../components/ui'
import { dayMonth } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import type { FlowDetail } from '../../types'

// Wide: date, payee (the rest), account, category, amount. Compact: no account column, and in a
// narrow box the category sits on a second line, under the payee.
const PAYMENT_COLUMNS = {
  wide: 'grid-cols-[3.5rem_minmax(0,1fr)_8rem_12rem_6rem]',
  compact: 'grid-cols-[3.5rem_minmax(0,1fr)_6rem] @lg:grid-cols-[3.5rem_minmax(0,1fr)_auto_6rem]',
}
const UNDER_THE_PAYEE = 'col-start-2 row-start-2 justify-self-start @lg:col-start-auto @lg:row-start-auto'

type Payment = FlowDetail['transactions'][number]
interface Moved {
  tx: Payment
  from: string | null
  to: string
}

const UNDO_MS = 10_000
const UNCATEGORISED = 'Uncategorised'

// The payments behind a payee (level 3). Each has its category; changing it saves straight away
// and the whole flow redraws. A payment that leaves this category stays in the list, struck
// through, with Undo for ten seconds.
export function PaymentsList({
  title,
  detail,
  categories,
  currency,
  transactionsHref,
  onChanged,
  compact,
}: {
  title: string
  detail: FlowDetail
  categories: string[]
  currency: string
  transactionsHref: string
  onChanged: () => void
  compact?: boolean
}) {
  const [moved, setMoved] = useState<Moved[]>([])
  const [said, setSaid] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<Payment | null>(null)
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>())
  useEffect(() => {
    const all = timers.current
    return () => all.forEach((t) => clearTimeout(t))
  }, [])

  const here = detail.node.label
  const options = [...new Set([...categories, ...detail.transactions.map((t) => t.category).filter((c): c is string => !!c)])].sort((a, b) => a.localeCompare(b))

  async function change(tx: Payment, category: string) {
    setError(null)
    const from = tx.category
    try {
      await api.put(`/transactions/${tx.id}`, { category })
    } catch (e) {
      setError(errorText(e, 'Could not save the category'))
      return
    }
    if (category !== here) {
      setMoved((m) => [...m.filter((x) => x.tx.id !== tx.id), { tx: { ...tx, category }, from, to: category }])
      const t = setTimeout(() => setMoved((m) => m.filter((x) => x.tx.id !== tx.id)), UNDO_MS)
      timers.current.set(tx.id, t)
      setSaid(`Moved to ${category}. The flow has been redrawn.`)
    } else {
      setSaid(`${category} updated.`)
    }
    onChanged()
  }

  async function undo(m: Moved) {
    clearTimeout(timers.current.get(m.tx.id))
    try {
      await api.put(`/transactions/${m.tx.id}`, { category: m.from ?? '' })
    } catch (e) {
      setError(errorText(e, 'Could not undo'))
      return
    }
    setMoved((list) => list.filter((x) => x.tx.id !== m.tx.id))
    setSaid(`Moved back to ${m.from ?? UNCATEGORISED}.`)
    onChanged()
  }

  const rows: { tx: Payment; moved?: Moved }[] = [
    ...detail.transactions.filter((t) => !moved.some((m) => m.tx.id === t.id)).map((tx) => ({ tx })),
    ...moved.map((m) => ({ tx: m.tx, moved: m })),
  ].sort((a, b) => (a.tx.posted_on === b.tx.posted_on ? b.tx.id - a.tx.id : a.tx.posted_on < b.tx.posted_on ? 1 : -1))

  const select = (tx: Payment, label: string) => (
    <Select aria-label={label} value={tx.category ?? ''} onChange={(e) => void change(tx, e.target.value)} className="w-full medium:w-48">
      {!tx.category && <option value="">Needs a category</option>}
      {options.map((c) => (
        <option key={c} value={c}>
          {c}
        </option>
      ))}
    </Select>
  )

  return (
    <section aria-label={title} className="rounded-tile-compact bg-surface p-tile-compact shadow-tile medium:rounded-tile medium:px-6 medium:py-5.5">
      <h2 className="text-heading font-semibold text-ink">
        {title} <span className="ml-1 text-small font-normal text-muted">highlighted in the chart</span>
      </h2>
      <p aria-live="polite" className="sr-only">
        {said}
      </p>
      {error && <ErrorText>{error}</ErrorText>}
      <RowTable columns={compact ? PAYMENT_COLUMNS.compact : PAYMENT_COLUMNS.wide} className="mt-2 divide-y divide-line">
        {rows.map(({ tx, moved: m }) => (
          <li key={tx.id} className={clsx(ROW, 'items-center gap-y-1 py-2.5 text-sm', m && 'text-muted')}>
            <span className="text-small text-muted">{dayMonth(tx.posted_on)}</span>
            <span className={clsx('min-w-0 truncate', m ? 'line-through' : 'text-ink')}>{tx.payee ?? tx.description}</span>
            {!compact && (
              <span className="truncate text-small text-muted" title={tx.account_name ?? undefined}>
                {tx.account_name}
              </span>
            )}
            <span className={clsx('min-w-0', compact && UNDER_THE_PAYEE)}>
              {m ? (
                <span className="flex items-center gap-2 text-small">
                  Moved to {m.to}.
                  <Button variant="ghost" className="px-2 py-1" onClick={() => void undo(m)}>
                    Undo
                  </Button>
                </span>
              ) : compact ? (
                <button type="button" onClick={() => setEditing(tx)} className="rounded-full bg-surface-2 px-2.5 py-1 text-small text-ink focus-visible:outline-2 focus-visible:outline-accent">
                  {tx.category ?? 'Needs a category'}
                  <span className="sr-only">, change the category of {tx.description} on {dayMonth(tx.posted_on)}</span>
                </button>
              ) : (
                select(tx, `Category for ${tx.description} on ${dayMonth(tx.posted_on)}`)
              )}
            </span>
            <span className={clsx('figure text-right', m ? 'line-through' : 'text-ink')}>{formatMinor(tx.amount_minor, currency)}</span>
          </li>
        ))}
      </RowTable>
      <p className="mt-3 text-small text-muted">
        {detail.truncated ? (
          <>
            Showing the newest {detail.transactions.length} of {detail.count}.{' '}
            <RouterLink href={transactionsHref} className="font-semibold text-accent hover:underline">
              See all in Transactions
            </RouterLink>
          </>
        ) : (
          <>
            {detail.count} {detail.count === 1 ? 'payment' : 'payments'}, {formatMinor(detail.total_minor, currency)}. Change a category here and the flow redraws.
          </>
        )}
      </p>
      {editing && (
        <Modal title={`Category for ${editing.description}`} onClose={() => setEditing(null)}>
          <p className="mb-3 text-sm text-muted">
            {dayMonth(editing.posted_on)}, {formatMinor(editing.amount_minor, currency)}, {editing.account_name}
          </p>
          {select(editing, 'Category')}
          <div className="mt-4 flex justify-end">
            <Button variant="ghost" onClick={() => setEditing(null)}>
              Done
            </Button>
          </div>
        </Modal>
      )}
    </section>
  )
}
