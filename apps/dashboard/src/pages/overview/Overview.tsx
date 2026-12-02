import { useMemo } from 'react'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { SearchBox } from '../../components/search/SearchBox'
import { AttentionBanner, Card, ErrorState, Skeleton } from '../../components/ui'
import { now } from '../../lib/clock'
import { isoDate, monthName, monthsBefore } from '../../lib/dates'
import { useHousehold, useCloseStatus, type CloseStatus } from '../../lib/household'
import { useApi } from '../../lib/useApi'
import { isWide, usePersonView, useSizeClass, useUrlState } from '../../lib/useUrlState'
import type { Account, FxRate, Overview as OverviewData } from '../../types'
import { BiggestAccountsTile } from './BiggestAccountsTile'
import { ByPersonTile } from './ByPersonTile'
import { CloseTile, closeLabel } from './CloseTile'
import { ComingUpTile } from './ComingUpTile'
import { FLOW_PERIODS, FlowTile, type FlowPeriod } from './FlowTile'
import { NetWorthTile, RANGES, RANGE_MONTHS, type HeroChart, type HeroRange } from './NetWorthTile'
import { FirstRun } from './FirstRun'
import { SpendingUsualTile } from './SpendingUsualTile'

const DAY = 86_400_000
const FX_STALE_DAYS = 7

// What needs the person, in one sentence: statements not in yet, exchange rates too old or missing.
export function attentionItems(close: CloseStatus | null, overview: OverviewData | null, rates: FxRate[], today: string): string[] {
  const items: string[] = []
  if (close && !close.closed) {
    const month = monthName(`${close.month}-01`)
    for (const a of close.accounts) if (a.needs_statement && !a.has_statement) items.push(`${a.name} has no ${month} statement yet`)
  }
  if (overview) {
    const names = new Map(overview.accounts.map((a) => [a.account_id, a.name]))
    for (const w of overview.warnings) if (w.code === 'missing_fx') items.push(`${names.get(w.account_id) ?? 'An account'} has no exchange rate`)
    const foreign = [...new Set(overview.accounts.filter((a) => a.currency !== overview.reporting_currency && a.gbp_balance !== null).map((a) => a.currency))].sort()
    for (const cur of foreign) {
      const newest = rates.filter((r) => r.base === cur || r.quote === cur).map((r) => r.as_of).sort().pop()
      if (!newest) continue
      const days = Math.round((Date.parse(today) - Date.parse(newest)) / DAY)
      if (days > FX_STALE_DAYS) items.push(`the ${cur} rate is ${days} days old`)
    }
  }
  return items
}

// The household at a glance.
// Searches offered under the search box (the demo records their answers).
export const SEARCH_SUGGESTIONS = ['Food', 'Mortgage']

export default function Overview() {
  const size = useSizeClass()
  const wide = isWide(size)
  const compact = size === 'compact'
  const { members } = useHousehold()
  const [view] = usePersonView()
  const [chart, setChart] = useUrlState<HeroChart>('chart', 'net', { values: ['net', 'both'] })
  const [range, setRange] = useUrlState<HeroRange>('range', '1Y', { values: RANGES })
  const [flow, setFlow] = useUrlState<FlowPeriod>('flow', 'latest', { values: FLOW_PERIODS })
  const today = useMemo(() => isoDate(now()), [])
  const start = useMemo(() => isoDate(monthsBefore(now(), RANGE_MONTHS[range])), [range])
  const recent = useMemo(() => isoDate(monthsBefore(now(), 2)), [])

  const overview = useApi<OverviewData>(`/reports/overview?${new URLSearchParams({ view, start, end: today })}`)
  const accounts = useApi<Account[]>('/accounts')
  const rates = useApi<FxRate[]>('/fx-rates')
  const close = useCloseStatus()
  const data = overview.data && overview.data.kpis ? overview.data : null
  const accountList = Array.isArray(accounts.data) ? accounts.data : []
  const items = attentionItems(close.data, data, Array.isArray(rates.data) ? rates.data : [], today)
  const action = close.data ? { label: close.data.closed ? 'See the month' : closeLabel(close.data), href: '/inbox' } : { label: 'Inbox', href: '/inbox' }
  const firstRun = data !== null && data.accounts.length === 0 && Array.isArray(accounts.data) && accounts.data.length === 0

  const shortcuts = close.data ? { [closeLabel(close.data).toLowerCase()]: '/inbox' } : {}

  const hero = (
    <div aria-busy={overview.loading && !data} className="h-full">
      {data ? (
        <NetWorthTile data={data} chart={chart} range={range} onChart={setChart} onRange={setRange} compact={!wide} />
      ) : overview.error ? (
        <Card title="Net worth">
          <ErrorState onRetry={overview.reload} />
        </Card>
      ) : (
        <Card title="Net worth">
          <Skeleton className="h-14 w-60" />
          <Skeleton className="mt-4 h-44" />
        </Card>
      )}
    </div>
  )

  if (firstRun) return <FirstRun members={members} />

  if (!wide) {
    return (
      <>
        <PageHeader title="Overview" person />
        <SearchBox placeholder="Search" shortcuts={shortcuts} className="mb-4" />
        <div className="grid grid-cols-1 gap-3 medium:grid-cols-2 medium:gap-4">
          <div className="medium:col-span-2">{hero}</div>
          <AttentionBanner items={items} action={action} link={RouterLink} compact className="medium:col-span-2" />
          <CloseTile compact />
          <FlowTile period={flow} onPeriod={setFlow} view={view} compact />
          <div className="medium:col-span-2">
            <ComingUpTile compact={compact} />
          </div>
        </div>
      </>
    )
  }

  return (
    <>
      <h1 className="sr-only">Overview</h1>
      <SearchBox
        placeholder="Search accounts, payees and pages"
        suggestions={[...SEARCH_SUGGESTIONS, ...(close.data && !close.data.closed ? [closeLabel(close.data)] : [])]}
        shortcuts={shortcuts}
        className="mb-4"
      />
      <AttentionBanner items={items} action={action} link={RouterLink} className="mb-4" />
      <div className="grid grid-cols-12 gap-4 large:gap-5">
        {/* Where the money went leads (two thirds); net worth sits beside it. */}
        <div className="col-span-12 large:col-span-8">
          <FlowTile period={flow} onPeriod={setFlow} view={view} />
        </div>
        <div className="col-span-12 large:col-span-4">{hero}</div>
        {members.length > 1 && (
          <div className="col-span-12 expanded:col-span-6 large:col-span-4">
            <ByPersonTile members={members} start={recent} end={today} />
          </div>
        )}
        <div className={members.length > 1 ? 'col-span-12 expanded:col-span-6 large:col-span-4' : 'col-span-12 expanded:col-span-6'}>
          <ComingUpTile />
        </div>
        <div className={members.length > 1 ? 'col-span-12 large:col-span-4' : 'col-span-12 expanded:col-span-6'}>
          <CloseTile />
        </div>
        <div className="col-span-12 large:col-span-7">
          <SpendingUsualTile view={view} />
        </div>
        <div className="col-span-12 large:col-span-5">
          {data ? <BiggestAccountsTile rows={data.accounts} accounts={accountList} members={members} currency={data.reporting_currency} /> : <Card title="Biggest accounts"><Skeleton className="h-40" /></Card>}
        </div>
      </div>
    </>
  )
}
