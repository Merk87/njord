import { Line, LineChart, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import SeriesLegend from '../../components/charts/SeriesLegend'
import { DataTable, TableToggle, useTableView } from '../../components/charts/TableView'
import { Card, SegmentedControl } from '../../components/ui'
import { dayMonth, longDate } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useReducedMotion } from '../../lib/motion'
import { usePalette } from '../../theme'
import type { PlannerAccount } from '../../types'
import { tooltipStyle } from '../../components/charts/common'

export type Days = '30' | '60' | '90'
export const DAYS: readonly Days[] = ['30', '60', '90']

// "Will we dip below the buffer, and when?": the account's balance day by day as a step line (if
// nothing is moved, and dashed after the suggested move), the buffer as a line, the lowest point
// labelled, and the payments as ticks under the axis. Every figure comes from the planner.
// `c` is the plan's currency (the general one): every balance here is converted into it.
export function DayByDay({ a, c, days, onDays, moved }: { a: PlannerAccount; c: string; days: Days; onDays: (d: Days) => void; moved: boolean }) {
  const p = usePalette()
  const reduced = useReducedMotion()
  const [table, setTable] = useTableView(`cash-${a.account_id}`)
  const before = a.daily_before ?? a.daily ?? []
  const after = new Map((a.daily ?? []).map((d) => [d.on, d.balance_minor]))
  const showAfter = moved && !!a.daily && a.lowest_minor !== a.lowest_before_minor
  const data = before.map((d) => ({ on: d.on, before: d.balance_minor, after: after.get(d.on) }))
  const low = before.find((d) => d.balance_minor === a.lowest_before_minor) ?? null
  const dips = a.lowest_before_minor < a.buffer_minor
  const first = before[0]?.on
  const last = before[before.length - 1]?.on
  const span = first && last ? Date.parse(last) - Date.parse(first) : 0
  const ticks = a.events.filter((e) => e.kind === 'item')

  return (
    <Card title={`${a.name}, day by day`} action={<SegmentedControl label="Days ahead" options={DAYS.map((d) => ({ value: d, label: `${d} days` }))} value={days} onChange={onDays} />}>
      {data.length < 2 ? (
        <p className="text-sm text-muted">No day-by-day figures for this account yet.</p>
      ) : table ? (
        <DataTable
          className="max-h-80 overflow-y-auto"
          caption={`${a.name}, balance at the end of each day`}
          columns={['Day', 'If nothing moves', ...(showAfter ? ['After the move'] : [])]}
          rows={data.map((d) => [longDate(d.on), formatMinor(d.before, c), ...(showAfter ? [d.after !== undefined ? formatMinor(d.after, c) : '–'] : [])])}
        />
      ) : (
        <div role="img" aria-label={`${a.name} over ${days} days: ${dips && low ? `drops to ${formatWhole(low.balance_minor, c)} on ${dayMonth(low.on)}, below its ${formatWhole(a.buffer_minor, c)} buffer` : `stays above its ${formatWhole(a.buffer_minor, c)} buffer`}`}>
          <ResponsiveContainer width="100%" height={260} initialDimension={{ width: 640, height: 260 }}>
            <LineChart data={data} margin={{ top: 22, right: 16, left: 8, bottom: 22 }}>
              <XAxis dataKey="on" hide />
              {/* The buffer is always in range, so its line still shows when the balance stays under it */}
              <YAxis hide domain={[(min: number) => Math.min(min, a.buffer_minor), (max: number) => Math.max(max, a.buffer_minor)]} />
              <Tooltip formatter={(v) => formatMinor(Number(v), c)} labelFormatter={(l) => longDate(String(l))} {...tooltipStyle(p)} />
              {a.buffer_minor > 0 && (
                <ReferenceLine y={a.buffer_minor} stroke={p.warn} strokeDasharray="4 4" label={{ value: `Buffer ${formatWhole(a.buffer_minor, c)}`, position: 'insideBottomRight', fill: p.warn, fontSize: 12 }} />
              )}
              <Line type="stepAfter" dataKey="before" name="If nothing moves" stroke={p.assets} strokeWidth={2.5} dot={false} isAnimationActive={!reduced} />
              {showAfter && <Line type="stepAfter" dataKey="after" name="After the move" stroke={p.ok} strokeWidth={2} strokeDasharray="6 5" dot={false} isAnimationActive={!reduced} />}
              {low && (
                <ReferenceDot
                  x={low.on}
                  y={low.balance_minor}
                  r={5}
                  fill={dips ? p.danger : p.ink}
                  stroke={p.surface}
                  label={{ value: `${formatWhole(low.balance_minor, c)} on ${dayMonth(low.on)}`, position: dips ? 'bottom' : 'top', fill: dips ? p.danger : p.ink, fontSize: 12, fontWeight: 600 }}
                />
              )}
            </LineChart>
          </ResponsiveContainer>
          <div aria-hidden="true" className="relative mx-4 mt-1 h-3">
            {span > 0 &&
              ticks.map((e, i) => (
                <span key={`${e.on}-${i}`} className={e.amount_minor < 0 ? 'absolute top-0 h-3 w-px bg-ink' : 'absolute top-0 h-3 w-px bg-ok'} style={{ left: `${((Date.parse(e.on) - Date.parse(first!)) * 100) / span}%` }} />
              ))}
          </div>
          <div className="mx-4 flex justify-between text-label text-muted">
            <span>{first && dayMonth(first)}</span>
            <span>{last && dayMonth(last)}</span>
          </div>
          <SeriesLegend
            items={[
              { label: 'If nothing moves', colour: p.assets },
              ...(showAfter ? [{ label: 'After the move', colour: p.ok, dashed: true }] : []),
              ...(a.buffer_minor > 0 ? [{ label: 'Buffer', colour: p.warn, dashed: true }] : []),
              ...(ticks.some((e) => e.amount_minor < 0) ? [{ label: 'Payment out', colour: p.ink, tick: true }] : []),
              ...(ticks.some((e) => e.amount_minor >= 0) ? [{ label: 'Money in', colour: p.ok, tick: true }] : []),
            ]}
          />
        </div>
      )}
      <p className="mt-2 text-small text-muted">A projection, not a balance.</p>
      <TableToggle on={table} onChange={setTable} className="mt-1" />
    </Card>
  )
}
