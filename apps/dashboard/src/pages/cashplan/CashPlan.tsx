import clsx from 'clsx'
import { useState } from 'react'
import { api, errorText } from '../../api/client'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { Badge, Button, Card, EmptyState, ErrorState, ErrorText, Input, Skeleton, Toggle } from '../../components/ui'
import { dayMonthLong, longDate } from '../../lib/dates'
import { formatMinor, formatWhole, plainAmount } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { useSizeClass, useUrlState } from '../../lib/useUrlState'
import { useHousehold } from '../../lib/household'
import type { CashPlanData, PlannerAccount, PlannerItem, PlannerTransfer } from '../../types'
import { DAYS, DayByDay, type Days } from './DayByDay'

const SOURCE: Record<PlannerItem['source'], string> = { history: 'from your history', flow: 'scheduled money', card: 'card bill' }

// "I have moved it" hides a suggestion until the plan changes: the next balance or import gives
// the account a new opening date, and the suggestion a new signature.
const signature = (t: PlannerTransfer, to: PlannerAccount | undefined) => `njord-moved-${t.from_account_id}-${t.to_account_id}-${t.suggested_minor}-${to?.opening_as_of ?? ''}`
const remembered = (key: string, store: Storage) => {
  try {
    return store.getItem(key) === '1'
  } catch {
    return false
  }
}
const remember = (key: string, store: Storage) => {
  try {
    store.setItem(key, '1')
  } catch {
    // not kept; the suggestion comes back next time
  }
}

const dips = (a: PlannerAccount) => a.lowest_before_minor < a.buffer_minor

// Will each current account cover what is coming, and if not, what to move and when.
export default function CashPlan() {
  const compact = useSizeClass() === 'compact'
  const [days, setDays] = useUrlState<Days>('days', '30', { values: DAYS })
  const plan = useApi<CashPlanData>(`/planner?days=${days}`)
  const p = plan.data && Array.isArray(plan.data.accounts) ? plan.data : null
  const { currency } = useHousehold()
  const c = p?.currency ?? currency // the plan is in the general currency
  const target = p?.transfers[0]?.to_account_id ?? p?.accounts.find(dips)?.account_id ?? p?.accounts[0]?.account_id
  const [accountParam, setAccount] = useUrlState('account', String(target ?? ''))
  const account = p?.accounts.find((a) => String(a.account_id) === accountParam) ?? p?.accounts.find((a) => a.account_id === target) ?? p?.accounts[0]
  const [error, setError] = useState<string | null>(null)
  const [, redraw] = useState(0)
  const [showChart, setShowChart] = useState(false)

  async function save(action: () => Promise<unknown>): Promise<boolean> {
    setError(null)
    try {
      await action()
      plan.reload()
      return true
    } catch (e) {
      setError(errorText(e))
      return false
    }
  }

  const transfer = p && account ? p.transfers.find((t) => t.to_account_id === account.account_id) : undefined
  const from = transfer && p ? p.accounts.find((a) => a.account_id === transfer.from_account_id) : undefined
  const key = transfer ? signature(transfer, account) : ''
  const hidden = !!transfer && (remembered(key, localStorage) || remembered(key, sessionStorage))

  const header = <PageHeader title="Cash plan" sentence="Will each current account cover what is coming? Based on the last three months and your scheduled money." />
  if (plan.error && !p) {
    return (
      <>
        {header}
        <ErrorState onRetry={plan.reload} />
      </>
    )
  }
  if (!p) {
    return (
      <>
        {header}
        <Skeleton className="h-72" />
      </>
    )
  }
  if (p.accounts.length === 0) {
    return (
      <>
        {header}
        <Card>
          <EmptyState action={{ label: 'Add an account', href: '/accounts' }} link={RouterLink}>
            No current accounts to plan for yet.
          </EmptyState>
        </Card>
      </>
    )
  }

  const chips = (
    <div role="group" aria-label="Account" className="flex flex-wrap gap-2">
      {p.accounts.map((a) => {
        const on = a.account_id === account?.account_id
        return (
          <button
            key={a.account_id}
            type="button"
            aria-pressed={on}
            onClick={() => setAccount(String(a.account_id))}
            className={clsx(
              'inline-flex min-h-11 items-center gap-2 rounded-full px-3.5 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent',
              on ? 'bg-ink font-semibold text-page' : 'bg-surface text-ink shadow-tile hover:bg-surface-2',
            )}
          >
            <span aria-hidden="true" className={clsx('size-2 rounded-full', dips(a) ? 'bg-danger' : 'bg-ok')} />
            {a.name}
            <span className={clsx('text-small', on ? 'text-page/80' : dips(a) ? 'text-danger' : 'text-muted')}>{dips(a) ? 'dips' : 'fine'}</span>
          </button>
        )
      })}
    </div>
  )

  const whatToDo = account && (
    <Card title="What to do">
      {p.shortfall_minor > 0 && (
        <p role="alert" className="mb-2 text-sm font-semibold text-danger">
          No current account can cover this without dropping below its own buffer. Even after the moves the paying account ends up {formatMinor(p.shortfall_minor, c)} under its buffer before the next income.
        </p>
      )}
      {transfer && !hidden ? (
        <>
          <p className="text-question text-ink">
            Move {formatWhole(transfer.suggested_minor, c)} from {transfer.from_name} to {transfer.to_name} by {dayMonthLong(transfer.by)}.
          </p>
          <p className="mt-2 text-sm text-muted">
            Then {account.name} stays above its {formatWhole(account.buffer_minor, c)} buffer until {dayMonthLong(p.end)}.{from ? ` ${from.name} keeps at least ${formatWhole(from.lowest_minor, c)}.` : ''} It needs {formatWhole(transfer.amount_minor, c)}; the suggestion is rounded up.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              onClick={() => {
                remember(key, localStorage)
                redraw((n) => n + 1)
              }}
            >
              I have moved it
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                remember(key, sessionStorage)
                redraw((n) => n + 1)
              }}
            >
              Not now
            </Button>
          </div>
          <p className="mt-2 text-label text-muted">“I have moved it” records nothing; the suggestion comes back if the next balance or import still shows the dip.</p>
        </>
      ) : transfer && hidden ? (
        <p className="text-sm text-ink">You said you have moved it. The plan updates with the next balance or import.</p>
      ) : dips(account) ? (
        <p className="text-sm text-ink">{account.name} dips below its buffer and no other account has room to cover it.</p>
      ) : (
        <p className="text-sm text-ink">Nothing to move: {account.name} stays above its {formatWhole(account.buffer_minor, c)} buffer until {dayMonthLong(p.end)}.</p>
      )}
      {account.native_opening_minor !== null && account.fx_rate && account.fx_as_of && (
        <p className="mt-2 text-small text-muted">{`Held in ${account.currency} ${formatMinor(account.native_opening_minor, account.currency)}, converted at ${account.fx_rate.replace(/0+$/, '').replace(/\.$/, '')} (${longDate(account.fx_as_of)}). Everything here is in pounds.`}</p>
      )}
      {p.notes.map((n) => (
        <p key={n} className="mt-2 text-small text-warn">
          {n}
        </p>
      ))}
      <p className="mt-3 text-small text-muted">{`Expected in over ${days} days: ${formatMinor(p.income_minor, c)}. Expected out: ${formatMinor(p.outgoings_minor, c)}.`}</p>
    </Card>
  )

  const items = p.items.filter((i) => i.account_id === account?.account_id)
  const payments = account && (
    <Card title="Payments the plan expects" subtitle={account.name} action={<RouterLink href="/plan?tab=scheduled" className="text-sm font-semibold text-accent hover:underline">Add a payment</RouterLink>}>
      <p className="mb-2 text-small text-muted">Switch off anything that will not repeat. A payment that varies uses the median of its last three; set the amount you expect.</p>
      {items.length === 0 ? (
        <p className="text-sm text-muted">No repeating payments found for this account.</p>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((i) => (
            <ItemRow key={`${i.account_id}-${i.key}`} item={i} c={c} onSave={(body) => save(() => api.put('/planner/items', body))} />
          ))}
        </ul>
      )}
    </Card>
  )

  const buffers = (
    <Card title="Buffers">
      <p className="mb-2 text-small text-muted">The least each account should keep. The plan suggests a move when an account would go below it. Saved when you leave the field.</p>
      <ul className="divide-y divide-line">
        {p.accounts.map((a) => (
          <BufferRow key={a.account_id} a={a} c={c} onSave={(buffer) => save(() => api.put(`/planner/buffers/${a.account_id}`, { buffer }))} />
        ))}
      </ul>
    </Card>
  )

  return (
    <>
      {header}
      {error && <ErrorText>{error}</ErrorText>}
      {compact ? (
        <div className="space-y-4">
          {whatToDo}
          {chips}
          {account && (showChart ? <DayByDay a={account} c={c} days={days} onDays={setDays} moved={!!transfer} /> : (
            <Button variant="ghost" className="w-full" onClick={() => setShowChart(true)}>
              See day by day
            </Button>
          ))}
          {payments}
          {buffers}
        </div>
      ) : (
        <div className="space-y-4">
          {chips}
          <div className="grid grid-cols-12 gap-4">
            <div className="col-span-12 large:col-span-8">{account && <DayByDay a={account} c={c} days={days} onDays={setDays} moved={!!transfer} />}</div>
            <div className="col-span-12 large:col-span-4">{whatToDo}</div>
            <div className="col-span-12 large:col-span-8">{payments}</div>
            <div className="col-span-12 large:col-span-4">{buffers}</div>
          </div>
        </div>
      )}
    </>
  )
}

function BufferRow({ a, c, onSave }: { a: PlannerAccount; c: string; onSave: (buffer: string) => Promise<boolean> }) {
  const [buffer, setBuffer] = useState(plainAmount(a.buffer_minor, c))
  return (
    <li className="flex items-center justify-between gap-3 py-2">
      <span className="text-sm text-ink">{a.name}</span>
      <Input
        aria-label={`Buffer for ${a.name}`}
        className="w-28 text-right"
        kind="money"
        currency={c}
        value={buffer}
        onChange={(e) => setBuffer(e.target.value)}
        onBlur={() => {
          if (buffer.trim() && buffer !== plainAmount(a.buffer_minor, c)) void onSave(buffer)
        }}
      />
    </li>
  )
}

// One expected payment: whether it counts, its own name with the
// bank's wording underneath, and the amount to expect.
function ItemRow({ item, c, onSave }: { item: PlannerItem; c: string; onSave: (body: Record<string, unknown>) => Promise<boolean> }) {
  const [amount, setAmount] = useState(plainAmount(item.amount_minor, c))
  const [naming, setNaming] = useState(false)
  const [name, setName] = useState(item.label)
  const oneOff = item.months <= 1
  async function saveName() {
    if (await onSave({ account_id: item.account_id, key: item.key, label: name })) setNaming(false)
  }
  return (
    <li className={clsx('flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5', item.ignored && 'opacity-60')}>
      <Toggle label={`Counts: ${item.label}`} hideLabel checked={!item.ignored} onChange={(on) => void onSave({ account_id: item.account_id, key: item.key, ignored: !on })} />
      <span className="w-12 text-small text-muted">{item.day ? `on ${item.day}` : ''}</span>
      <div className="min-w-0 flex-1">
        {naming ? (
          <span className="flex flex-wrap items-center gap-1">
            <Input aria-label={`Name for ${item.detected_label}`} kind="text" className="w-48" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
            <Button variant="ghost" onClick={() => void saveName()}>
              Save name
            </Button>
            <Button variant="ghost" onClick={() => { setName(item.label); setNaming(false) }}>
              Cancel
            </Button>
          </span>
        ) : (
          <>
            <span className="text-sm text-ink">{item.label}</span>{' '}
            {item.direction === 'in' && <Badge tone="ok">income</Badge>}{' '}
            <button type="button" className="text-label text-muted underline" aria-label={`Rename ${item.label}`} onClick={() => { setName(item.label); setNaming(true) }}>
              rename
            </button>
            <span className="block text-label text-muted">
              {[item.variable ? 'varies, median of last 3' : null, item.ignored ? (oneOff ? 'one-off, not counted' : 'not counted') : null, SOURCE[item.source]].filter(Boolean).join(' · ')}
              {item.variable && <span className="sr-only">varies</span>}
            </span>
            {item.label !== item.detected_label && <span className="block text-label text-muted">{`Bank shows: ${item.detected_label}`}</span>}
          </>
        )}
      </div>
      <span className="flex items-center gap-1">
        <Input aria-label={`Amount for ${item.label}`} className="w-28 text-right" kind="money" currency={c} value={amount} onChange={(e) => setAmount(e.target.value)} />
        <Button variant="ghost" disabled={amount === plainAmount(item.amount_minor, c)} onClick={() => void onSave({ account_id: item.account_id, key: item.key, amount })}>
          Save
        </Button>
      </span>
    </li>
  )
}

