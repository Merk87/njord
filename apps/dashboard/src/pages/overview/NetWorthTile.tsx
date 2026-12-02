import clsx from 'clsx'
import { Area, AreaChart, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { dataQualityNote, qualityOf } from '../../components/charts/common'
import { DataTable, TableToggle, useTableView } from '../../components/charts/TableView'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, SegmentedControl } from '../../components/ui'
import { addMonths, dayMonthLong, longDate, monthName, monthOf, monthShortYear } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useReducedMotion } from '../../lib/motion'
import { usePalette } from '../../theme'
import type { Overview } from '../../types'

export type HeroChart = 'net' | 'both'
export type HeroRange = '6M' | '1Y' | 'All'
export const RANGES: readonly HeroRange[] = ['6M', '1Y', 'All']
export const RANGE_MONTHS: Record<HeroRange, number> = { '6M': 6, '1Y': 12, All: 120 }

// "Are we better or worse off?": one figure, what it compares with, its trend and what it is made of.
export function NetWorthTile({
  data,
  chart,
  range,
  onChart,
  onRange,
  compact,
}: {
  data: Overview
  chart: HeroChart
  range: HeroRange
  onChart: (c: HeroChart) => void
  onRange: (r: HeroRange) => void
  compact?: boolean
}) {
  const p = usePalette()
  const reduced = useReducedMotion()
  const [table, setTable] = useTableView('net-worth')
  const c = data.reporting_currency
  const k = data.kpis
  const first = data.series.findIndex((s) => s.assets !== 0 || s.liabilities !== 0)
  const series = first <= 0 ? data.series : data.series.slice(first)
  const estimated = data.accounts.filter((a) => (a.estimated_months ?? 0) > 0).map((a) => a.name)
  const quality = dataQualityNote(series, longDate, estimated)
  const previous = monthName(`${addMonths(monthOf(data.as_of), -1)}-01`)
  const change = k.change_vs_previous_month
  const year = k.change_vs_12_months_ago
  const tone = (n: number) => (n > 0 ? 'text-ok' : n < 0 ? 'text-danger' : 'text-muted')
  const label = chart === 'net' ? `Net worth over ${series.length} points, ${formatWhole(k.net_worth, c)} on ${dayMonthLong(data.as_of)}` : `Assets and owed over ${series.length} points`

  return (
    <Card
      title="Net worth"
      subtitle={dayMonthLong(data.as_of)}
      action={
        !compact && (
          <RouterLink href="/accounts#made-of" className="text-sm font-semibold text-accent hover:underline">
            What it is made of
          </RouterLink>
        )
      }
      className="h-full"
    >
      <p className="figure-display text-[3rem] text-ink medium:text-display">{formatWhole(k.net_worth, c)}</p>
      <div className="mt-3 flex flex-wrap gap-2 text-sm">
        {change !== null && (
          <span className={clsx('figure rounded-full bg-surface-2 px-2.5 py-0.5', tone(change))}>
            {formatWhole(change, c, { sign: true })} since the end of {previous}
          </span>
        )}
        {!compact && year !== null && year !== undefined && (
          <span className="figure rounded-full bg-surface-2 px-2.5 py-0.5 text-muted">{formatWhole(year, c, { sign: true })} in 12 months</span>
        )}
      </div>

      {!compact && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <SegmentedControl
            label="What the chart shows"
            options={[
              { value: 'net', label: 'Net worth' },
              { value: 'both', label: 'Assets and owed' },
            ]}
            value={chart}
            onChange={onChart}
          />
          <SegmentedControl label="Range" options={RANGES} value={range} onChange={onRange} />
        </div>
      )}

      {series.length > 1 && !table && (
        <figure className="mt-3">
          <div role="img" aria-label={label}>
            <ResponsiveContainer width="100%" height={compact ? 96 : 180} initialDimension={{ width: 480, height: compact ? 96 : 180 }}>
              {chart === 'net' ? (
                <AreaChart data={series} margin={{ top: 6, right: 4, left: 4, bottom: 0 }}>
                  <XAxis dataKey="date" hide />
                  <YAxis hide domain={['dataMin', 'dataMax']} />
                  <Tooltip formatter={(v) => formatMinor(Number(v), c)} labelFormatter={(l) => longDate(String(l))} contentStyle={{ background: p.surface, border: 'none', borderRadius: 12, color: p.ink }} />
                  <Area type="monotone" dataKey="net_worth" name="Net worth" stroke={p.assets} strokeWidth={2.5} fill={p.assets} fillOpacity={0.1} isAnimationActive={!reduced} />
                </AreaChart>
              ) : (
                <LineChart data={series} margin={{ top: 6, right: 4, left: 4, bottom: 0 }}>
                  <XAxis dataKey="date" hide />
                  <YAxis hide />
                  <Tooltip formatter={(v) => formatMinor(Number(v), c)} labelFormatter={(l) => longDate(String(l))} contentStyle={{ background: p.surface, border: 'none', borderRadius: 12, color: p.ink }} />
                  <Line type="monotone" dataKey="assets" name="Assets" stroke={p.assets} strokeWidth={2.5} dot={false} isAnimationActive={!reduced} />
                  <Line type="monotone" dataKey="liabilities" name="Owed" stroke={p.liabilities} strokeWidth={2.5} strokeDasharray="5 4" dot={false} isAnimationActive={!reduced} />
                </LineChart>
              )}
            </ResponsiveContainer>
          </div>
          <figcaption className="mt-1 flex justify-between text-label text-muted">
            <span>{monthShortYear(series[0].date)}</span>
            {chart === 'both' && (
              <span>
                Solid: assets. Dashed: owed.
              </span>
            )}
            <span>{monthShortYear(series[series.length - 1].date)}</span>
          </figcaption>
        </figure>
      )}
      {table && (
        <DataTable
          className="mt-3 max-h-64 overflow-y-auto"
          caption="Net worth by date"
          columns={['Date', 'Net worth', 'Assets', 'Owed', 'Data']}
          rows={series.map((s) => [longDate(s.date), formatMinor(s.net_worth, c), formatMinor(s.assets, c), formatMinor(s.liabilities, c), qualityOf(s)])}
        />
      )}
      {quality && <p className="mt-2 text-[13px] text-muted">{quality}</p>}
      {!compact && <TableToggle on={table} onChange={setTable} className="mt-2" />}

      {!compact && (
        <dl className="mt-4 grid grid-cols-3 gap-3 border-t border-line pt-4">
          {(
            [
              ['Assets', k.assets],
              ['Owed', k.liabilities],
              ['Ready money', k.liquid_net_worth],
            ] as const
          ).map(([name, v]) => (
            <div key={name}>
              <dt className="text-[13px] text-muted">{name}</dt>
              <dd className="figure text-ink">{formatWhole(v, c)}</dd>
            </div>
          ))}
        </dl>
      )}
    </Card>
  )
}
