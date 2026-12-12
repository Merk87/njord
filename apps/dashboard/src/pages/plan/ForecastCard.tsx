import { useMemo, useState } from 'react'
import { Area, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, errorText } from '../../api/client'
import { DataTable, TableToggle, useTableView } from '../../components/charts/TableView'
import { Button, Card, ErrorState, ErrorText, Input, ROW, RowTable, SegmentedControl, Skeleton } from '../../components/ui'
import { now } from '../../lib/clock'
import { isoDate, longDate, monthShortYear, monthsBefore } from '../../lib/dates'
import { typeLabel } from '../../lib/labels'
import { formatMinor, formatWhole } from '../../lib/money'
import { useReducedMotion } from '../../lib/motion'
import { useApi } from '../../lib/useApi'
import { useUrlState } from '../../lib/useUrlState'
import { usePalette } from '../../theme'
import type { Forecast, GrowthRow, Overview } from '../../types'
import { tooltipStyle } from '../../components/charts/common'

export type Years = '1' | '5' | '10'
export const YEARS: readonly Years[] = ['1', '5', '10']

// "Will we be fine in years?": what happened (solid, to today), the projection (dashed) and the
// range if growth is one point higher or lower (shaded), with the assumptions beside it.
export default function ForecastCard() {
  const p = usePalette()
  const reduced = useReducedMotion()
  const [years, setYears] = useUrlState<Years>('years', '5', { values: YEARS })
  const months = Number(years) * 12
  const today = useMemo(() => isoDate(now()), [])
  const start = useMemo(() => isoDate(monthsBefore(now(), months)), [months])
  const data = useApi<Forecast>(`/forecast?months=${months}`)
  const history = useApi<Overview>(`/reports/overview?start=${start}&end=${today}`)
  const growth = useApi<GrowthRow[]>('/forecast/assumptions')
  const [table, setTable] = useTableView('forecast')
  const f = data.data && Array.isArray(data.data.series) ? data.data : null
  const h = history.data && Array.isArray(history.data.series) ? history.data.series : []
  const c = f?.reporting_currency ?? 'GBP'
  const last = f?.series[f.series.length - 1]
  const low = new Map((f?.low ?? []).map((x) => [x.date, x.net_worth]))
  const high = new Map((f?.high ?? []).map((x) => [x.date, x.net_worth]))
  const past = h.filter((x) => x.date < (f?.series[0]?.date ?? today) && (x.assets !== 0 || x.liabilities !== 0))
  const rows = [
    ...past.map((x) => ({ date: x.date, actual: x.net_worth })),
    ...(f?.series ?? []).map((x, i) => ({
      date: x.date,
      actual: i === 0 && past.length > 0 ? x.net_worth : undefined,
      projected: x.net_worth,
      range: low.has(x.date) && high.has(x.date) ? [low.get(x.date)!, high.get(x.date)!] : undefined,
    })),
  ]
  const startOfProjection = f?.series[0]?.date

  return (
    <div className="grid grid-cols-12 gap-4">
      <div className="col-span-12 large:col-span-8">
        <Card title="Net worth forecast" subtitle="A projection, never a balance" action={<SegmentedControl label="Years ahead" options={YEARS.map((y) => ({ value: y, label: `${y} ${y === '1' ? 'year' : 'years'}` }))} value={years} onChange={setYears} />}>
          {data.error && !f && <ErrorState onRetry={data.reload} />}
          {!f && !data.error && <Skeleton className="h-72" />}
          {f && last && (
            <>
              <p className="mb-3 text-sm text-ink">
                <span className="figure text-question">{formatWhole(last.net_worth, c)}</span> in {monthShortYear(last.date)}
                {f.low && f.high && (
                  <span className="text-muted">
                    {' '}
                    ({formatWhole(f.low[f.low.length - 1].net_worth, c)} to {formatWhole(f.high[f.high.length - 1].net_worth, c)} if growth is a point lower or higher)
                  </span>
                )}
                .
              </p>
              {table ? (
                <DataTable
                  className="max-h-80 overflow-y-auto"
                  caption="Net worth, history and projection"
                  columns={['Date', 'What happened', 'Projection', 'Growth a point lower', 'Growth a point higher']}
                  rows={rows.filter((_, i) => i % 3 === 0 || i === rows.length - 1).map((r) => [longDate(r.date), r.actual !== undefined ? formatMinor(r.actual, c) : '–', 'projected' in r && r.projected !== undefined ? formatMinor(r.projected, c) : '–', 'range' in r && r.range ? formatMinor(r.range[0], c) : '–', 'range' in r && r.range ? formatMinor(r.range[1], c) : '–'])}
                />
              ) : (
                <div role="img" aria-label={`Net worth: what happened to today, then projected to ${formatWhole(last.net_worth, c)} in ${monthShortYear(last.date)}`}>
                  <ResponsiveContainer width="100%" height={280} initialDimension={{ width: 640, height: 280 }}>
                    <ComposedChart data={rows} margin={{ top: 12, right: 12, left: 4, bottom: 0 }}>
                      <XAxis dataKey="date" tickFormatter={(d) => String(d).slice(0, 4)} stroke={p.muted} tick={{ fill: p.muted, fontSize: 12 }} minTickGap={56} tickLine={false} />
                      <YAxis hide domain={['auto', 'auto']} />
                      <Tooltip formatter={(v) => (Array.isArray(v) ? `${formatMinor(Number(v[0]), c)} to ${formatMinor(Number(v[1]), c)}` : formatMinor(Number(v), c))} labelFormatter={(l) => longDate(String(l))} {...tooltipStyle(p)} />
                      <Area type="monotone" dataKey="range" name="Growth a point lower or higher" stroke="none" fill={p.assets} fillOpacity={0.12} isAnimationActive={!reduced} />
                      <Line type="monotone" dataKey="actual" name="What happened" stroke={p.ink} strokeWidth={2.5} dot={false} connectNulls isAnimationActive={!reduced} />
                      <Line type="monotone" dataKey="projected" name="Projection" stroke={p.assets} strokeWidth={2.5} strokeDasharray="6 5" dot={false} isAnimationActive={!reduced} />
                      {startOfProjection && <ReferenceLine x={startOfProjection} stroke={p.muted} label={{ value: 'Today', position: 'insideTopRight', fill: p.muted, fontSize: 12 }} />}
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              )}
              <p className="mt-2 text-small text-muted">Solid: what happened. Dashed: projection. Shaded: if growth is 1 point higher or lower.</p>
              <TableToggle on={table} onChange={setTable} className="mt-1" />
              {f.mortgages.map((m) => (
                <p key={m.account_id} className="mt-2 text-sm text-muted">{`${m.name}: ${m.repaid_on ? `projected to be repaid on ${longDate(m.repaid_on)}` : 'not repaid within the projected period'}.`}</p>
              ))}
              {f.unallocated_minor !== 0 && <p className="mt-1 text-sm text-muted">{`Includes ${formatMinor(f.unallocated_minor, c)} of income that appears in no account, kept as cash.`}</p>}
              {f.warnings.map((w) => (
                <p key={w} role="alert" className="mt-1 text-sm text-warn">
                  {w}
                </p>
              ))}
              <ul className="mt-3 list-disc space-y-1 pl-5 text-small text-muted">
                {f.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            </>
          )}
        </Card>
      </div>
      <div className="col-span-12 large:col-span-4">
        <Card title="Assumptions" subtitle="a year, nominal">
          <p className="mb-3 text-small text-muted">Every figure here is yours to change. Njord promises no returns. The default is 0%; negative values are allowed.</p>
          {/* The account, its yearly growth field, %, Save. */}
          <RowTable columns="grid-cols-[minmax(0,1fr)_5rem_auto_auto]" className="divide-y divide-line">
            {growth.data?.map((g) => (
              <GrowthRowEditor
                key={`${g.account_id}-${g.growth}`}
                row={g}
                onSaved={() => {
                  growth.reload()
                  data.reload()
                }}
              />
            ))}
          </RowTable>
          {growth.data?.length === 0 && <p className="text-sm text-muted">No asset accounts yet.</p>}
        </Card>
      </div>
    </div>
  )
}

function GrowthRowEditor({ row, onSaved }: { row: GrowthRow; onSaved: () => void }) {
  const [value, setValue] = useState(row.growth)
  const [error, setError] = useState<string | null>(null)
  if (row.from_terms) {
    return (
      <li className={`${ROW} py-2 text-sm`}>
        <span className="col-span-full text-ink">{row.name}</span>
        <span className="col-span-full text-small text-muted">{`${row.growth}% AER from its fixed-rate terms (change them on the account’s Details)`}</span>
      </li>
    )
  }
  async function save() {
    setError(null)
    try {
      await api.put(`/forecast/assumptions/${row.account_id}`, { growth: value })
      onSaved()
    } catch (e) {
      setError(errorText(e))
    }
  }
  return (
    // The field is a cell, so a reason it gives, like an error, takes the whole width under the row.
    <li className={`${ROW} items-center gap-y-1 py-2 text-sm`}>
      <span className="min-w-0">
        <span className="block truncate text-ink">{row.name}</span>
        <span className="text-label text-muted">{typeLabel(row.type)}</span>
      </span>
      <Input aria-label={`Yearly growth for ${row.name}`} className="w-20 text-right" kind="rate" negative value={value} onChange={(e) => setValue(e.target.value)} />
      <span className="text-muted">%</span>
      <Button variant="ghost" onClick={() => void save()} disabled={value === row.growth}>
        Save
      </Button>
      {error && (
        <div className="col-span-full">
          <ErrorText>{error}</ErrorText>
        </div>
      )}
    </li>
  )
}
