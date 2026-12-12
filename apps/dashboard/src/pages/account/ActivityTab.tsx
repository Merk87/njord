import clsx from 'clsx'
import { useState } from 'react'
import { api, errorText } from '../../api/client'
import { RouterLink } from '../../components/shell/RouterLink'
import { Badge, Card, EmptyState, ErrorState, ErrorText, Input, MoneyRow, ROW, RowTable, Select, SkeletonRows } from '../../components/ui'
import { now } from '../../lib/clock'
import { addMonths, dayMonth, dayMonthLong, isoDate, monthName, monthOf } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { useQueryState } from '../../lib/useUrlState'
import { useHousehold } from '../../lib/household'
import type { Account, AccountRow, CashPlanData, CategorySuggestions, Transaction } from '../../types'
import { BalanceLine } from './BalanceLine'

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/
// A month of payments. Wide: date, payee, category (a badge or the picker, w-40), amount. Compact
// rows are MoneyRows: payee with the date and category under it, then the amount.
const ACTIVITY_COLUMNS = { wide: 'grid-cols-[3.5rem_minmax(0,1fr)_10rem_6rem]', compact: 'grid-cols-[minmax(0,1fr)_auto]' }
// What is coming up: date, what, amount.
const COMING_COLUMNS = 'grid-cols-[3.5rem_minmax(0,1fr)_auto]'

// Activity: a month of transactions, the ones without a category named in place, and on wider
// screens the balance over a year and what is coming up.
export function ActivityTab({ account, row, wide }: { account: Account; row: AccountRow | null; wide: boolean }) {
  const { get, set } = useQueryState()
  const current = monthOf(isoDate(now()))
  // Without a month in the address, open on the month of the newest payment (early in a month the
  // current one is usually empty).
  const newest = useApi<{ total: number; items: Transaction[] }>(`/transactions?account_id=${account.id}&limit=1`)
  const newestMonth = newest.data?.items?.[0] ? monthOf(newest.data.items[0].posted_on) : null
  const fallback = newestMonth ?? current
  const asked = get('month')
  const month = asked && MONTH.test(asked) ? asked : fallback
  const q = get('q') ?? ''
  const [typed, setTyped] = useState(q)
  const params = new URLSearchParams({ account_id: String(account.id), month, limit: '200' })
  if (q) params.set('q', q)
  const tx = useApi<{ total: number; items: Transaction[] }>(newest.data || newest.error || asked ? `/transactions?${params}` : null)
  const cats = useApi<CategorySuggestions>('/categories/suggestions')
  const [error, setError] = useState<string | null>(null)
  const items = tx.data && Array.isArray(tx.data.items) ? tx.data.items : null
  const needs = items?.filter((t) => !t.category && !t.excluded).length ?? 0
  const months = Array.from({ length: 13 }, (_, i) => addMonths(current, -i))

  async function name(t: Transaction, category: string) {
    setError(null)
    try {
      await api.put(`/transactions/${t.id}`, { category })
      tx.reload()
    } catch (e) {
      setError(errorText(e, 'Could not save the category'))
    }
  }

  const list = (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <form
          role="search"
          className="min-w-0 flex-1"
          onSubmit={(e) => {
            e.preventDefault()
            set({ q: typed.trim() || null }, 'replace')
          }}
        >
          <Input kind="text" type="search" aria-label="Search this account" placeholder="Search this account" value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={100} />
        </form>
        <Select aria-label="Month" className="w-44" value={month} onChange={(e) => set({ month: e.target.value === fallback ? null : e.target.value })}>
          {months.map((m) => (
            <option key={m} value={m}>
              {monthName(`${m}-01`)} {m.slice(0, 4)}
            </option>
          ))}
        </Select>
        {items && (
          <p className="ml-auto text-small text-muted">
            {tx.data!.total} {tx.data!.total === 1 ? 'transaction' : 'transactions'}
            {needs > 0 && `, ${needs} ${needs === 1 ? 'needs' : 'need'} a category`}
          </p>
        )}
      </div>
      {error && <ErrorText>{error}</ErrorText>}
      <div aria-busy={tx.loading && !items}>
        {tx.error && !items && <ErrorState onRetry={tx.reload} />}
        {!items && !tx.error && <SkeletonRows rows={8} />}
        {items && items.length === 0 && (
          <EmptyState action={{ label: 'Add a statement', href: '/inbox?step=1' }} link={RouterLink}>
            No transactions in {monthName(`${month}-01`)}{q ? ` matching “${q}”` : ''}.
          </EmptyState>
        )}
        {items && items.length > 0 && (
          <RowTable columns={wide ? ACTIVITY_COLUMNS.wide : ACTIVITY_COLUMNS.compact} className="divide-y divide-line">
            {items.map((t) => {
              const payee = t.payee ?? t.description
              const category = t.category ? (
                <Badge>{t.category}</Badge>
              ) : t.excluded ? (
                <Badge>Left out</Badge>
              ) : (
                <Select aria-label={`Category for ${payee} on ${dayMonth(t.posted_on)}`} className="w-40 border-warn" value="" onChange={(e) => e.target.value && void name(t, e.target.value)}>
                  <option value="">Needs a category</option>
                  {(cats.data?.categories ?? []).map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
              )
              return wide ? (
                <li key={t.id} className={clsx(ROW, 'items-center py-2 text-sm')}>
                  <span className="text-small text-muted">{dayMonth(t.posted_on)}</span>
                  <span className="min-w-0 truncate text-ink">{payee}</span>
                  <span className="min-w-0">{category}</span>
                  <span className={clsx('figure text-right', t.amount_minor > 0 ? 'text-ok' : 'text-ink')}>{formatMinor(t.amount_minor, t.currency, { sign: t.amount_minor > 0 })}</span>
                </li>
              ) : (
                <li key={t.id} className={ROW}>
                  <MoneyRow
                    title={payee}
                    secondary={
                      <span className="flex flex-wrap items-center gap-1.5">
                        {dayMonth(t.posted_on)} {category}
                      </span>
                    }
                    amount={formatMinor(t.amount_minor, t.currency, { sign: t.amount_minor > 0 })}
                    amountClassName={t.amount_minor > 0 ? 'text-ok' : undefined}
                  />
                </li>
              )
            })}
          </RowTable>
        )}
      </div>
    </Card>
  )

  return (
    <div className="grid grid-cols-12 gap-4">
      <div className="col-span-12 large:col-span-8">{list}</div>
      <div className="col-span-12 space-y-4 large:col-span-4">
        <AccountSide account={account} row={row} />
      </div>
    </div>
  )
}

// The balance over a year with the buffer, and what the cash plan expects next.
function AccountSide({ account, row }: { account: Account; row: AccountRow | null }) {
  const plan = useApi<CashPlanData>(account.type === 'current' ? '/planner?days=14' : null)
  const p = plan.data && Array.isArray(plan.data.accounts) ? plan.data.accounts.find((a) => a.account_id === account.id) : undefined
  const transfer = plan.data?.transfers?.find((t) => t.to_account_id === account.id)
  const { currency } = useHousehold()
  const c = plan.data?.currency ?? currency // the plan is in the general currency
  return (
    <>
      {row && <BalanceLine row={row} buffer={p?.buffer_minor ?? null} />}
      {p && (
        <Card
          title="Coming up"
          action={
            <RouterLink href={`/cash-plan?account=${account.id}`} className="text-sm font-semibold text-accent hover:underline">
              Cash plan
            </RouterLink>
          }
        >
          {p.events.length === 0 ? (
            <p className="text-sm text-muted">Nothing due in the next 14 days.</p>
          ) : (
            <RowTable columns={COMING_COLUMNS} className="divide-y divide-line">
              {p.events.slice(0, 6).map((e, i) => (
                <li key={`${e.on}-${i}`} className={clsx(ROW, 'items-center py-2 text-sm')}>
                  <span className="text-small text-muted">{dayMonth(e.on)}</span>
                  <span className="min-w-0 truncate text-ink">{e.label}</span>
                  <span className={clsx('figure text-right', e.amount_minor > 0 ? 'text-ok' : 'text-ink')}>{formatMinor(e.amount_minor, c, { sign: e.amount_minor > 0 })}</span>
                </li>
              ))}
            </RowTable>
          )}
          {p.first_breach && p.lowest_before_minor < p.buffer_minor && (
            <p className="mt-2 text-sm font-semibold text-danger">
              Drops to {formatWhole(p.lowest_before_minor, c)} on {dayMonthLong(p.first_breach)}
            </p>
          )}
          {transfer && (
            <RouterLink
              href={`/cash-plan?account=${account.id}`}
              className="mt-3 flex min-h-11 items-center justify-center rounded-control bg-accent px-3.5 py-2 text-sm font-semibold text-page hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              Move {formatWhole(transfer.suggested_minor, c)} from {transfer.from_name}
            </RouterLink>
          )}
        </Card>
      )}
      <div className="flex flex-wrap gap-2">
        <RouterLink href={`?tab=balances&record=1`} className="rounded-control border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:bg-surface-2">
          Record a balance
        </RouterLink>
        <RouterLink href={`/inbox?step=1`} className="rounded-control border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:bg-surface-2">
          Add a statement
        </RouterLink>
      </div>
    </>
  )
}
