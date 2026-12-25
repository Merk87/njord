import clsx from 'clsx'
import { useState } from 'react'
import { api, errorText } from '../../api/client'
import CategorisePanel, { NamedPayees } from '../../components/spending/CategorisePanel'
import { RouterLink } from '../../components/shell/RouterLink'
import { Button, Card, EmptyState, ErrorState, ErrorText, Input, Modal, ROW, RowTable, Select, SkeletonRows } from '../../components/ui'
import { dayMonth } from '../../lib/dates'
import { useHousehold } from '../../lib/household'
import { restrictEvent } from '../../lib/inputs'
import { formatMinor } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { isWide, memberIdOf, usePersonView, useQueryState, useSizeClass } from '../../lib/useUrlState'
import type { Account, CategoryRules, CategorySuggestions, Transaction } from '../../types'

const PAGE = 50
const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/
// Date, payee (the rest), category, amount, Counts. In a narrow box the category and Counts sit on
// a second line, under the payee and the amount.
const TX_COLUMNS = 'grid-cols-[3.5rem_minmax(0,1fr)_6rem] @xl:grid-cols-[3.5rem_minmax(0,1fr)_9rem_6rem_auto]'
const SECOND_LINE = 'row-start-2 @xl:col-start-auto @xl:row-start-auto'

// Every payment, filtered in the address (?q=&account=&month=&category=&needs=category), with the
// payees that still need a category beside it.
export function TransactionsView() {
  const wide = isWide(useSizeClass())
  const { get, set } = useQueryState()
  const { currency, members } = useHousehold()
  const [view] = usePersonView()
  const q = get('q') ?? ''
  const account = get('account')
  const monthParam = get('month')
  const month = monthParam && MONTH.test(monthParam) ? monthParam : null
  const category = get('category')
  const needs = get('needs') === 'category'
  const [shown, setShown] = useState(PAGE)
  const [typed, setTyped] = useState(q)
  const [error, setError] = useState<string | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  const [sheet, setSheet] = useState<'needs' | 'named' | null>(null)

  const accounts = useApi<Account[]>('/accounts')
  const all = Array.isArray(accounts.data) ? accounts.data : []
  // The person switch narrows the list to the accounts that person owns a share of.
  const member = memberIdOf(view)
  const theirs = member === null ? null : all.filter((a) => a.owners.some((o) => o.member_id === member)).map((a) => a.id)
  const params = new URLSearchParams({ limit: String(shown) })
  if (account) params.set('account_id', account)
  if (month) params.set('month', month)
  if (q) params.set('q', q)
  if (category) params.set('category', category)
  if (needs) params.set('needs_category', 'true')
  const list = useApi<{ total: number; items: Transaction[] }>(`/transactions?${params}`)
  const suggestions = useApi<CategorySuggestions>('/categories/suggestions')
  const rules = useApi<CategoryRules>('/categories/rules')
  const items = list.data && Array.isArray(list.data.items) ? list.data.items.filter((t) => !theirs || theirs.includes(t.account_id)) : null
  const nameOf = (id: number) => all.find((a) => a.id === id)?.name ?? `#${id}`
  const open = all.filter((a) => a.status === 'active')
  const categories = suggestions.data?.categories ?? []
  const payees = suggestions.data?.payees ?? []
  const named = rules.data?.rules ?? []

  const filter = (patch: Record<string, string | null>) => {
    setShown(PAGE)
    set(patch, 'replace')
  }
  const reloadAll = () => {
    list.reload()
    suggestions.reload()
    rules.reload()
  }
  async function patch(t: Transaction, body: { excluded?: boolean; category?: string }) {
    setError(null)
    try {
      await api.put(`/transactions/${t.id}`, body)
      setSaid(body.category !== undefined ? `${body.category || 'Category'} saved for ${t.payee ?? t.description}.` : body.excluded ? 'Left out of the reports.' : 'Counted in the reports again.')
      reloadAll()
    } catch (e) {
      setError(errorText(e))
    }
  }
  const changed = (note: string) => {
    setSaid(note)
    reloadAll()
  }

  const needsTile = (
    <Card title="Needs a category" subtitle={payees.length ? `${payees.length} ${payees.length === 1 ? 'payee' : 'payees'}` : undefined}>
      {suggestions.data && payees.length === 0 ? (
        <p className="text-sm text-muted">Every payee has a category.</p>
      ) : suggestions.data ? (
        <CategorisePanel key={payees.map((p) => p.payee).join('|')} suggestions={suggestions.data} currency={currency} onChanged={changed} />
      ) : (
        <SkeletonRows rows={3} />
      )}
      <p className="mt-3 text-small text-muted">A category you give a payee applies to all its payments, past and future. Change one payment by hand and it keeps yours.</p>
      {named.length > 0 && (
        <button type="button" onClick={() => setSheet('named')} className="mt-2 text-sm font-semibold text-accent hover:underline">
          Payees you have named ({named.length})
        </button>
      )}
    </Card>
  )

  return (
    <>
      <p aria-live="polite" className="sr-only">
        {said}
      </p>
      {!wide && payees.length > 0 && (
        <button type="button" onClick={() => setSheet('needs')} className="mb-3 flex w-full items-center justify-between rounded-control bg-warn/10 px-4 py-2.5 text-left text-sm text-ink">
          <span>
            {payees.length} {payees.length === 1 ? 'payee needs' : 'payees need'} a category.
          </span>{' '}
          <span className="font-semibold text-accent">Name them</span>
        </button>
      )}
      <div className="grid grid-cols-12 gap-4 spanning:grid-cols-2">
        <div className="col-span-12 large:col-span-8 spanning:col-span-1">
          <Card>
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <form
                role="search"
                className="min-w-48 flex-1"
                onSubmit={(e) => {
                  e.preventDefault()
                  filter({ q: typed.trim() || null })
                }}
              >
                <Input kind="text" type="search" aria-label="Search payments" placeholder="Search payee or description" value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={100} />
              </form>
              <Select aria-label="Account" className="w-44" value={account ?? ''} onChange={(e) => filter({ account: e.target.value || null })}>
                <option value="">All accounts</option>
                {open.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </Select>
              <Input type="month" aria-label="Month" className="w-40" value={month ?? ''} onChange={(e) => filter({ month: e.target.value || null })} />
              <Select aria-label="Category" className="w-40" value={category ?? ''} onChange={(e) => filter({ category: e.target.value || null })}>
                <option value="">All categories</option>
                {categories.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
              <button
                type="button"
                aria-pressed={needs}
                onClick={() => filter({ needs: needs ? null : 'category' })}
                className={clsx('rounded-full px-3 py-1.5 text-sm', needs ? 'bg-ink font-semibold text-page' : 'bg-surface-2 text-ink hover:bg-line')}
              >
                Needs a category
              </button>
            </div>
            {list.data && items && (
              <p className="mb-2 text-small text-muted">
                {theirs
                  ? `${items.length} of the newest ${Math.min(shown, list.data.total)} are in accounts ${members.find((m) => m.id === member)?.name ?? 'this person'} has a share of`
                  : `${list.data.total} ${list.data.total === 1 ? 'transaction' : 'transactions'}`}
              </p>
            )}
            {error && <ErrorText>{error}</ErrorText>}
            <datalist id="tx-category-choices">
              {categories.map((c) => (
                <option key={c} value={c} />
              ))}
            </datalist>
            <div aria-busy={list.loading && !items}>
              {list.error && !items && <ErrorState onRetry={list.reload} />}
              {!items && !list.error && <SkeletonRows rows={8} />}
              {items && items.length === 0 && (
                <EmptyState action={{ label: 'Add a statement', href: '/inbox?step=1' }} link={RouterLink}>
                  No transactions match.
                </EmptyState>
              )}
              {items && items.length > 0 && (
                <RowTable columns={TX_COLUMNS} className="divide-y divide-line">
                  {items.map((t) => (
                    <li key={t.id} className={clsx(ROW, 'items-center gap-y-1 py-2 text-sm', t.excluded && 'opacity-60')}>
                      <span className="text-small text-muted">{dayMonth(t.posted_on)}</span>
                      <span className="min-w-0">
                        <span className="block truncate text-ink">{t.payee ?? t.description}</span>
                        <span className="block truncate text-label text-muted">{t.account_name ?? nameOf(t.account_id)}</span>
                      </span>
                      <input
                        aria-label={`Category for ${t.description}`}
                        list="tx-category-choices"
                        maxLength={80}
                        onChange={(e) => {
                          restrictEvent('text', { maxLength: 80 }, e)
                          // A pick from the list replaces the text in one go (Chrome says so; WebKit,
                          // the Mac app's engine, sends a bare input event): save it now, by leaving.
                          const how = (e.nativeEvent as InputEvent).inputType
                          if ((!how || how === 'insertReplacementText') && categories.includes(e.target.value)) e.currentTarget.blur()
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') e.currentTarget.blur()
                        }}
                        defaultValue={t.category ?? ''}
                        placeholder="Needs a category"
                        onBlur={(e) => {
                          if (e.target.value !== (t.category ?? '')) void patch(t, { category: e.target.value })
                        }}
                        className={clsx('col-start-2 w-full min-w-0 rounded-control border bg-transparent px-2 py-1 text-sm hover:border-line focus-visible:border-accent', SECOND_LINE, t.category ? 'border-transparent' : 'border-warn')}
                      />
                      <span className={clsx('figure text-right', t.amount_minor > 0 ? 'text-ok' : 'text-ink')}>{formatMinor(t.amount_minor, t.currency, { sign: t.amount_minor > 0 })}</span>
                      <label className={clsx('col-start-3 flex items-center gap-1 justify-self-end text-label text-muted', SECOND_LINE)}>
                        <input type="checkbox" aria-label={`Count ${t.description} in reports`} checked={!t.excluded} onChange={(e) => void patch(t, { excluded: !e.target.checked })} />
                        Counts
                      </label>
                    </li>
                  ))}
                </RowTable>
              )}
            </div>
            {list.data && list.data.total > shown && shown < 1000 && (
              <Button variant="ghost" className="mt-3" onClick={() => setShown(Math.min(shown + PAGE, 1000))}>
                Show {Math.min(PAGE, list.data.total - shown)} more
              </Button>
            )}
          </Card>
        </div>
        {wide && <div className="col-span-12 large:col-span-4 spanning:col-span-1">{needsTile}</div>}
      </div>
      {sheet === 'needs' && (
        <Modal title="Payees that need a category" onClose={() => setSheet(null)} wide>
          {needsTile}
        </Modal>
      )}
      {sheet === 'named' && suggestions.data && (
        <Modal title="Payees you have named" onClose={() => setSheet(null)} wide>
          <NamedPayees key={named.map((r) => `${r.payee}:${r.category}`).join('|')} rules={named} categories={categories} currency={currency} onChanged={changed} />
        </Modal>
      )}
    </>
  )
}
