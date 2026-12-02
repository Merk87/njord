import clsx from 'clsx'
import { useState } from 'react'
import { DataTable, TableToggle, useTableView } from '../../components/charts/TableView'
import { RouterLink } from '../../components/shell/RouterLink'
import MonthlyChart, { monthLabel } from '../../components/spending/MonthlyChart'
import RankedBars from '../../components/spending/RankedBars'
import { Card, EmptyState, ErrorState, SegmentedControl, Skeleton } from '../../components/ui'
import { monthName } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { usePersonView, useUrlState } from '../../lib/useUrlState'
import { usePalette } from '../../theme'
import type { SpendingReport } from '../../types'
import { UsualRows } from '../overview/SpendingUsualTile'

const list = (names: string[]) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`)

function Figure({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: 'ok' | 'danger' }) {
  return (
    <div className="rounded-[20px] bg-surface p-[18px] shadow-tile medium:rounded-tile medium:px-6 medium:py-5">
      <p className="text-sm text-muted">{label}</p>
      <p className={clsx('figure mt-1 text-title', tone === 'ok' ? 'text-ok' : tone === 'danger' ? 'text-danger' : 'text-ink')}>{value}</p>
      {hint && <p className="mt-0.5 text-[13px] text-muted">{hint}</p>}
    </div>
  )
}

// Spending (moved from the Spending panel): a typical month, money in and out month by month with
// the open month faint, each category against a usual month, and who the money goes to.
export function SpendingView() {
  const p = usePalette()
  const [view] = usePersonView()
  const [months, setMonths] = useUrlState<'6' | '12' | '24'>('months', '12', { values: ['6', '12', '24'] })
  const viewQ = view === 'household' ? '' : `&view=${encodeURIComponent(view)}`
  const res = useApi<SpendingReport>(`/reports/spending?months=${months}${viewQ}`)
  const [table, setTable] = useTableView('spending-months')
  const [side, setSide] = useState<'spending' | 'income'>('spending')
  const r = res.data && Array.isArray(res.data.months) ? res.data : null

  if (res.error && !r) return <ErrorState onRetry={res.reload} />
  if (!r) return <Skeleton className="h-96" />
  if (r.months_with_data === 0) {
    return (
      <Card>
        <EmptyState action={{ label: 'Add a statement', href: '/inbox?step=1' }} link={RouterLink}>
          No spending recorded yet.
        </EmptyState>
      </Card>
    )
  }
  const c = r.currency
  const t = r.typical
  const partial = r.partial_months.map(monthLabel)
  const usual = r.against_usual
  const spending = side === 'spending'
  const rows = spending
    ? r.payees.map((x) => ({ name: x.payee, minor: x.spending_minor, hint: `${x.count} payment${x.count === 1 ? '' : 's'}` }))
    : r.sources.map((x) => ({ name: x.payee, minor: x.income_minor, hint: `${x.count} payment${x.count === 1 ? '' : 's'}` }))

  return (
    <div className="space-y-4">
      <details className="rounded-tile bg-surface px-5 py-3 text-sm shadow-tile">
        <summary className="cursor-pointer font-semibold text-ink">How these figures are made</summary>
        <div className="mt-2 space-y-1 text-muted">
          <p>
            {r.internal_count
              ? `${r.internal_count} movements between your own accounts (${formatMinor(r.internal_minor ?? 0, c)} moved) and payments to household members are left out of income and spending.`
              : 'Moving money between your own accounts shows on both sides, so it is left out.'}{' '}
            A transfer is recognised when the same amount leaves one account and arrives in another within four days.
          </p>
          <p>Untick “Counts” on a payment in Transactions to leave it out of these reports. It still counts in balances and in the cash plan, because the money did move.</p>
          <p>A typical month is the median of the complete months in the range; a usual month for a category is the median of the six complete months before it.</p>
          {r.skipped_other_currency > 0 && (
            <p role="status" className="text-warn">{`${r.skipped_other_currency} transactions in other currencies are not included in these totals.`}</p>
          )}
        </div>
      </details>

      <div role="group" aria-label="A typical month" className="grid gap-3 medium:grid-cols-3">
        <Figure label="Income a month" value={formatWhole(t.income_minor, c)} hint={`typical of ${t.months} complete month${t.months === 1 ? '' : 's'}`} />
        <Figure label="Spending a month" value={formatWhole(t.spending_minor, c)} />
        <Figure
          label="Left over a month"
          value={formatWhole(t.net_minor, c, { sign: true })}
          tone={t.net_minor > 0 ? 'ok' : t.net_minor < 0 ? 'danger' : undefined}
          hint={t.saving_rate_bp === null ? 'No income in these months' : `${Math.round(t.saving_rate_bp / 100)}% of income`}
        />
      </div>

      <Card title="Money in and out, month by month" action={<SegmentedControl label="Months" options={[{ value: '6', label: '6 months' }, { value: '12', label: '12 months' }, { value: '24', label: '24 months' }]} value={months} onChange={setMonths} />}>
        {table ? (
          <DataTable
            caption="Money in and out by month"
            columns={['Month', 'In', 'Out', 'Net']}
            rows={[...r.months]
              .reverse()
              .filter((m) => m.income_minor || m.spending_minor)
              .map((m) => [`${monthLabel(m.month)}${r.partial_months.includes(m.month) ? ' (incomplete)' : ''}`, formatMinor(m.income_minor, c), formatMinor(m.spending_minor, c), formatMinor(m.net_minor, c, { sign: true })])}
          />
        ) : (
          <MonthlyChart report={r} />
        )}
        {partial.length > 0 && (
          <p className="mt-2 text-[13px] text-muted">{`${list(partial)} ${partial.length === 1 ? 'is' : 'are'} faint: some account has no entries up to the end of the month, so ${partial.length === 1 ? 'it is' : 'they are'} left out of the typical month.`}</p>
        )}
        <TableToggle on={table} onChange={setTable} className="mt-2" />
      </Card>

      <div className="grid grid-cols-12 gap-4">
        <div className="col-span-12 large:col-span-7">
          <Card title={usual ? `By category, ${monthName(`${usual.month}-01`)} against usual` : 'By category against usual'} subtitle="The line is your usual month">
            {usual && usual.categories.length > 0 ? <UsualRows data={usual} currency={c} rows={20} /> : <p className="text-sm text-muted">Not enough complete months to know a usual one yet.</p>}
          </Card>
        </div>
        <div className="col-span-12 large:col-span-5">
          <Card
            title={spending ? 'Who you pay most' : 'Where income comes from'}
            action={<SegmentedControl label="Show" options={[{ value: 'spending', label: 'Spending' }, { value: 'income', label: 'Income' }]} value={side} onChange={setSide} />}
          >
            <RankedBars label={spending ? 'Top payees' : 'Top sources'} rows={rows} currency={c} colour={spending ? p.flowEveryday : p.flowSource} />
          </Card>
        </div>
      </div>
    </div>
  )
}
