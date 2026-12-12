import clsx from 'clsx'
import { useMemo, useState } from 'react'
import Sparkline from '../../components/Sparkline'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { Badge, Button, Card, EmptyState, ErrorState, Meter, OwnerDots, SegmentedControl, SkeletonRows } from '../../components/ui'
import { ROW, RowTable } from '../../components/ui/RowTable'
import { now } from '../../lib/clock'
import { dayMonth, isoDate, monthName, monthsBefore, shortDate } from '../../lib/dates'
import { useHousehold, type CloseStatus } from '../../lib/household'
import { typeLabel } from '../../lib/labels'
import { formatMinor, formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { isWide, usePersonView, useSizeClass, useUrlState } from '../../lib/useUrlState'
import type { Account, AccountRow, FxRate, MarketsData, Member, Overview, SavingsAccount } from '../../types'
import { AddAccountDialog } from '../account/forms/accountForms'

type By = 'group' | 'person' | 'institution'
const DAY = 86_400_000

const signed = (r: AccountRow) => (r.gbp_balance === null ? null : r.kind === 'liability' ? -r.gbp_balance : r.gbp_balance)
const ageDays = (iso: string, today: string) => Math.round((Date.parse(today) - Date.parse(iso)) / DAY)

interface Context {
  close: CloseStatus | null
  rates: FxRate[]
  savings: SavingsAccount[]
  reporting: string
  today: string
}

// Small words on a row for what needs attention or explains the figure.
export function badgesFor(r: AccountRow, ctx: Context): { text: string; tone: 'warn' | 'neutral' | 'info' }[] {
  const out: { text: string; tone: 'warn' | 'neutral' | 'info' }[] = []
  const closeRow = ctx.close?.accounts.find((a) => a.account_id === r.account_id)
  if (ctx.close && closeRow && !closeRow.has_balance) out.push({ text: `No ${monthName(`${ctx.close.month}-01`)} balance`, tone: 'warn' })
  else if (r.stale) out.push({ text: r.last_as_of ? `Last balance ${dayMonth(r.last_as_of)}` : 'No balance yet', tone: 'warn' })
  const fixed = ctx.savings.find((s) => s.account_id === r.account_id)?.current?.fixed_until
  if (fixed && fixed >= ctx.today) out.push({ text: `Fixed until ${dayMonth(fixed)}`, tone: 'neutral' })
  if (r.currency !== ctx.reporting) {
    const newest = ctx.rates.filter((x) => x.base === r.currency || x.quote === r.currency).map((x) => x.as_of).sort().pop()
    if (!newest || r.gbp_balance === null) out.push({ text: 'No exchange rate', tone: 'warn' })
    else if (ageDays(newest, ctx.today) > 7) out.push({ text: `Rate ${ageDays(newest, ctx.today)} days old`, tone: 'warn' })
  }
  if ((r.estimated_months ?? 0) > 0) out.push({ text: 'Estimate', tone: 'info' })
  return out
}

// Ready money = liquid assets; Long term = assets that are not liquid; Owed = liabilities.
export const groupOf = (r: AccountRow) => (r.kind === 'liability' ? 'owed' : r.liquid ? 'ready' : 'long')

// The columns every account list shares, so the lists under each other line up too: who owns it,
// the name (the rest of the width), then the institution and trend once the box has room, the
// amount and the date. Fixed tracks, so a long amount or name never moves the other columns.
const LIST_COLUMNS = {
  compact: 'grid-cols-[2.25rem_minmax(0,1fr)_auto]',
  wide: 'grid-cols-[2.25rem_minmax(0,1fr)_8rem_3.5rem] @xl:grid-cols-[2.25rem_minmax(0,1fr)_9rem_8rem_3.5rem] @3xl:grid-cols-[2.25rem_minmax(0,1fr)_9rem_4.5rem_8rem_3.5rem]',
}

function Row({ r, account, members, ctx, compact }: { r: AccountRow; account?: Account; members: Member[]; ctx: Context; compact: boolean }) {
  const badges = badgesFor(r, ctx)
  const value = signed(r)
  return (
    <li className={ROW}>
      <RouterLink
        href={`/accounts/${r.account_id}`}
        className={clsx(ROW, '-mx-2 min-h-12 items-center rounded-control px-2 py-2 hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent')}
      >
        <span>{account && <OwnerDots owners={account.owners} members={members} bar={false} />}</span>
        <span className="min-w-0">
          <span className="flex flex-wrap items-center gap-1.5">
            <span className="text-sm font-semibold text-ink">{r.name}</span>
            {!compact && badges.map((b) => <Badge key={b.text} tone={b.tone}>{b.text}</Badge>)}
          </span>
          {compact ? (
            <span className="block text-small text-muted">{[r.institution, ...badges.map((b) => b.text)].join(' · ')}</span>
          ) : null}
        </span>
        {!compact && (
          <span className="hidden truncate text-small text-muted @xl:block" title={r.institution}>
            {r.institution}
          </span>
        )}
        {!compact && (
          <span className="hidden @3xl:block">
            <Sparkline values={r.sparkline} width={72} height={22} />
          </span>
        )}
        <span className="text-right">
          <span className="figure block text-sm text-ink">
            {value !== null ? formatMinor(value, ctx.reporting) : r.native_balance !== null ? formatMinor(r.native_balance, r.currency) : '–'}
          </span>
          {/* Converted into the general currency: the amount the account actually holds, small. */}
          {value !== null && r.currency !== ctx.reporting && r.native_balance !== null && (
            <span data-native className="figure block text-label text-muted">
              {formatMinor(r.kind === 'liability' ? -r.native_balance : r.native_balance, r.currency)}
            </span>
          )}
          {compact && r.last_as_of && <span className="block text-label text-muted">{dayMonth(r.last_as_of)}</span>}
        </span>
        {!compact && <span className="text-right text-small text-muted">{r.last_as_of ? dayMonth(r.last_as_of) : ''}</span>}
      </RouterLink>
    </li>
  )
}

// Every account, grouped the way a household thinks about it, and what the wealth is made of.
export default function Accounts() {
  const size = useSizeClass()
  const compact = !isWide(size)
  const { members, close } = useHousehold()
  const [view] = usePersonView()
  const [by, setBy] = useUrlState<By>('by', 'group', { values: ['group', 'person', 'institution'] })
  const [addParam, setAddParam] = useUrlState('add', '')
  const [addingLocal, setAdding] = useState(false)
  const adding = addingLocal || addParam === '1'
  const today = useMemo(() => isoDate(now()), [])
  const start = useMemo(() => isoDate(monthsBefore(now(), 12)), [])
  const overview = useApi<Overview>(`/reports/overview?${new URLSearchParams({ view, start, end: today })}`)
  const accounts = useApi<Account[]>('/accounts')
  const rates = useApi<FxRate[]>('/fx-rates')
  const savings = useApi<SavingsAccount[]>('/savings')
  const markets = useApi<MarketsData>('/markets')
  const o = overview.data && overview.data.kpis ? overview.data : null
  const list = Array.isArray(accounts.data) ? accounts.data : []
  const byId = new Map(list.map((a) => [a.id, a]))
  const c = o?.reporting_currency ?? 'GBP'
  const ctx: Context = { close, rates: Array.isArray(rates.data) ? rates.data : [], savings: Array.isArray(savings.data) ? savings.data : [], reporting: c, today }
  const active = (o?.accounts ?? []).filter((r) => byId.get(r.account_id)?.status !== 'closed')
  const closed = list.filter((a) => a.status === 'closed')
  const institutions = new Set(list.filter((a) => a.status !== 'closed').map((a) => a.institution))

  const sections: { key: string; title: string; total?: string; rows: AccountRow[] }[] = (() => {
    if (!o) return []
    if (by === 'group') {
      return [
        { key: 'ready', title: 'Ready money', total: formatWhole(o.liquidity.liquid, c), rows: active.filter((r) => groupOf(r) === 'ready') },
        { key: 'long', title: 'Long term', total: formatWhole(o.liquidity.illiquid, c), rows: active.filter((r) => groupOf(r) === 'long') },
        { key: 'owed', title: 'Owed', total: formatWhole(-o.kpis.liabilities, c), rows: active.filter((r) => groupOf(r) === 'owed') },
      ]
    }
    if (by === 'person') {
      const owners = (r: AccountRow) => byId.get(r.account_id)?.owners ?? []
      return [
        ...members.map((m) => ({ key: `m${m.id}`, title: m.name, rows: active.filter((r) => owners(r).length === 1 && owners(r)[0].member_id === m.id) })),
        { key: 'joint', title: 'Joint', rows: active.filter((r) => owners(r).length > 1) },
      ]
    }
    const inst = (r: AccountRow) => byId.get(r.account_id)?.institution ?? r.institution
    return [...new Set(active.map(inst))].sort().map((name) => ({ key: name, title: name, rows: active.filter((r) => inst(r) === name) }))
  })().filter((s) => s.rows.length > 0)

  const subtitle = list.length ? `${list.length - closed.length} accounts across ${institutions.size} ${institutions.size === 1 ? 'institution' : 'institutions'}` : undefined
  const look = needsALook(o, ctx, Array.isArray(markets.data?.holdings) && markets.data!.holdings.length > 0 ? markets.data!.as_of : null)

  const side = (
    <div className="space-y-4">
      {o && <MadeOf o={o} />}
      <Card title="Needs a look">
        {look.length === 0 ? (
          <p className="text-sm text-muted">Nothing needs a look.</p>
        ) : (
          <ul className="divide-y divide-line">
            {look.map((l) => (
              <li key={l.text} className="py-2 text-sm text-ink">
                {l.text}{' '}
                <RouterLink href={l.href} className="font-semibold text-accent hover:underline">
                  {l.action}
                </RouterLink>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {closed.length > 0 && (
        <details className="px-1">
          <summary className="cursor-pointer text-sm font-semibold text-accent">Closed accounts ({closed.length})</summary>
          <ul className="mt-2 space-y-1">
            {closed.map((a) => (
              <li key={a.id}>
                <RouterLink href={`/accounts/${a.id}`} className="text-sm text-ink hover:underline">
                  {a.name}
                </RouterLink>
                {a.closed_on && <span className="ml-2 text-small text-muted">closed {shortDate(a.closed_on)}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )

  return (
    <>
      <PageHeader
        title="Accounts"
        sentence={subtitle}
        person
        actions={
          <>
            {!compact && (
              <SegmentedControl
                label="Group accounts"
                options={[
                  { value: 'group', label: 'By group' },
                  { value: 'person', label: 'By person' },
                  { value: 'institution', label: 'By institution' },
                ]}
                value={by}
                onChange={setBy}
              />
            )}
            <Button onClick={() => setAdding(true)}>Add account</Button>
          </>
        }
      />
      {compact && (
        <SegmentedControl
          label="Group accounts"
          className="mb-3"
          options={[
            { value: 'group', label: 'By group' },
            { value: 'person', label: 'By person' },
            { value: 'institution', label: 'By institution' },
          ]}
          value={by}
          onChange={setBy}
        />
      )}
      <div className="grid grid-cols-12 gap-4 large:gap-5 spanning:grid-cols-2">
        <div className="col-span-12 space-y-4 large:col-span-8 spanning:col-span-1" aria-busy={overview.loading && !o}>
          {overview.error && !o && (
            <Card title="Accounts">
              <ErrorState onRetry={overview.reload} />
            </Card>
          )}
          {!o && !overview.error && (
            <Card>
              <SkeletonRows rows={6} />
            </Card>
          )}
          {o && list.length === 0 && (
            <Card>
              <EmptyState action={{ label: 'Start with your statements', href: '/start' }} link={RouterLink}>
                No accounts yet. The quickest way in is to start with your statements: Njord makes each account from its file, with the bank, the type and the last four digits filled in. Property, pensions and loans without statements are added by hand with Add account.
              </EmptyState>
            </Card>
          )}
          {sections.map((s) => (
            <Card key={s.key} title={s.title} subtitle={s.total ?? `${s.rows.length} ${s.rows.length === 1 ? 'account' : 'accounts'}`}>
              <RowTable columns={compact ? LIST_COLUMNS.compact : LIST_COLUMNS.wide} className="divide-y divide-line">
                {s.rows.map((r) => (
                  <Row key={r.account_id} r={r} account={byId.get(r.account_id)} members={members} ctx={ctx} compact={compact} />
                ))}
              </RowTable>
            </Card>
          ))}
        </div>
        <div className="col-span-12 large:col-span-4 spanning:col-span-1">{side}</div>
      </div>
      {adding && (
        <AddAccountDialog
          members={members}
          onClose={() => {
            setAdding(false)
            setAddParam('')
          }}
          onAdded={() => {
            setAdding(false)
            setAddParam('')
            accounts.reload()
            overview.reload()
          }}
        />
      )}
    </>
  )
}

// "What it is made of": assets only, by type, liquid against tied up, and other currencies.
function MadeOf({ o }: { o: Overview }) {
  const c = o.reporting_currency
  const assets = o.allocation.filter((a) => a.kind === 'asset' && a.amount > 0).sort((a, b) => b.amount - a.amount)
  const max = Math.max(1, ...assets.map((a) => a.amount))
  const foreign = o.currency_exposure.filter((e) => e.currency !== c && e.amount_gbp !== 0)
  const totalLiquidity = o.liquidity.liquid + o.liquidity.illiquid
  return (
    <section id="made-of" aria-labelledby="made-of-title" className="scroll-mt-6 rounded-tile-compact bg-surface p-tile-compact shadow-tile medium:rounded-tile medium:px-6 medium:py-5.5">
      <h2 id="made-of-title" className="text-heading font-semibold text-ink">
        What it is made of <span className="ml-2 text-small font-normal text-muted">Assets only</span>
      </h2>
      {totalLiquidity > 0 && (
        <div aria-hidden="true" className="mt-3 flex h-2.5 gap-0.5 overflow-hidden rounded-full">
          <span className="bg-ok" style={{ width: `${(o.liquidity.liquid * 100) / totalLiquidity}%` }} />
          <span className="bg-neutral" style={{ width: `${(o.liquidity.illiquid * 100) / totalLiquidity}%` }} />
        </div>
      )}
      <p className="mt-1.5 text-small text-muted">
        {formatWhole(o.liquidity.liquid, c)} liquid, {formatWhole(o.liquidity.illiquid, c)} tied up
      </p>
      {/* The type and its bar share the first column, the amount the second: one width for every
          row, so the bars all end at the same place. */}
      <RowTable columns="grid-cols-[minmax(0,1fr)_auto]" className="mt-3 gap-y-2.5">
        {assets.map((a) => (
          <li key={a.type} className={clsx(ROW, 'items-center gap-y-1 text-sm')}>
            <span className="text-ink">{typeLabel(a.type)}</span>
            <span className="figure row-span-2 text-right text-ink">{formatWhole(a.amount, c)}</span>
            <Meter label={typeLabel(a.type)} value={a.amount} max={max} valueText={formatWhole(a.amount, c)} fillClassName="bg-assets" />
          </li>
        ))}
      </RowTable>
      {foreign.length > 0 && (
        <p className="mt-3 text-small text-muted">
          In other currencies: {foreign.map((f) => `${formatWhole(f.amount_gbp, c)} (${f.currency})`).join(', ')}.{' '}
          <RouterLink href="/settings/rates" className="font-semibold text-accent hover:underline">
            Rates
          </RouterLink>
        </p>
      )}
    </section>
  )
}

// Each item says what is wrong and links to the fix.
export function needsALook(o: Overview | null, ctx: Context, pricesAsOf: string | null): { text: string; action: string; href: string }[] {
  const items: { text: string; action: string; href: string }[] = []
  if (ctx.close && !ctx.close.closed) {
    const month = monthName(`${ctx.close.month}-01`)
    for (const a of ctx.close.accounts) if (!a.has_balance) items.push({ text: `${a.name} has no ${month} balance.`, action: 'Add it', href: '/inbox?step=3' })
  }
  if (o) {
    const names = new Map(o.accounts.map((a) => [a.account_id, a.name]))
    for (const w of o.warnings) if (w.code === 'missing_fx') items.push({ text: `${names.get(w.account_id) ?? 'An account'} has no exchange rate.`, action: 'Add one', href: '/settings/rates' })
    const foreign = [...new Set(o.accounts.filter((a) => a.currency !== o.reporting_currency && a.gbp_balance !== null).map((a) => a.currency))].sort()
    for (const cur of foreign) {
      const newest = ctx.rates.filter((r) => r.base === cur || r.quote === cur).map((r) => r.as_of).sort().pop()
      if (newest && ageDays(newest, ctx.today) > 7) items.push({ text: `${cur} rate is ${ageDays(newest, ctx.today)} days old.`, action: 'Update', href: '/settings/rates' })
    }
  }
  for (const s of ctx.savings) {
    if (s.maturing_soon && s.current?.fixed_until) items.push({ text: `${s.name} fix ends on ${dayMonth(s.current.fixed_until)}.`, action: 'See rates', href: `/accounts/${s.account_id}?tab=details` })
  }
  if (pricesAsOf && ageDays(pricesAsOf.slice(0, 10), ctx.today) > 3) items.push({ text: `Share prices are ${ageDays(pricesAsOf.slice(0, 10), ctx.today)} days old.`, action: 'Refresh', href: '/markets' })
  return items
}
