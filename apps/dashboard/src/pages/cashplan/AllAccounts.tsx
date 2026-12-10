import { Line, LineChart, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import SeriesLegend from '../../components/charts/SeriesLegend'
import { DataTable, TableToggle, useTableView } from '../../components/charts/TableView'
import { tooltipStyle } from '../../components/charts/common'
import { Card, SegmentedControl } from '../../components/ui'
import { dayMonth, longDate } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useReducedMotion } from '../../lib/motion'
import type { Palette } from '../../lib/palette'
import { usePalette } from '../../theme'
import type { PlannerAccount } from '../../types'
import { DAYS, type Days } from './DayByDay'

// Accounts are not people, so their lines do not take the member colours (a member's colour on an
// account would read as "this person's account"). The data colours with no meaning on this page:
// not the accent, and not ok, warn or danger, which say after-the-move, buffer and dip here.
// Orange comes last: next to the danger dot that marks a dip it would hide it, in dark mode most.
// Past four accounts the colours repeat dashed; the legend and the words name every line.
const series = (p: Palette) => [p.flowHousing, p.flowSaved, p.neutral, p.flowEveryday]

type Row = { on: string } & { [key: `a${number}`]: number | undefined }

// "Will any account dip, and when?" for every current account at once: each account's balance day
// by day if nothing is moved, on one axis, with the lowest point marked where it falls below the
// account's buffer. Every figure comes from the planner; `c` is the plan's (general) currency.
export function AllAccounts({ accounts, c, days, onDays }: { accounts: PlannerAccount[]; c: string; days: Days; onDays: (d: Days) => void }) {
  const p = usePalette()
  const reduced = useReducedMotion()
  const [table, setTable] = useTableView('cash-all')
  const colours = series(p)
  const lines = accounts.map((a, i) => {
    const daily = a.daily_before ?? a.daily ?? []
    const dips = a.lowest_before_minor < a.buffer_minor
    const low = dips ? (daily.find((d) => d.balance_minor === a.lowest_before_minor) ?? null) : null
    return { a, key: `a${a.account_id}` as const, daily, dips, low, colour: colours[i % colours.length], dashed: Math.floor(i / colours.length) % 2 === 1 }
  })
  const byDay = new Map<string, Row>()
  for (const l of lines) {
    for (const d of l.daily) {
      const row: Row = byDay.get(d.on) ?? { on: d.on }
      row[l.key] = d.balance_minor
      byDay.set(d.on, row)
    }
  }
  const data = [...byDay.values()].sort((x, y) => (x.on < y.on ? -1 : x.on > y.on ? 1 : 0))
  const first = data[0]?.on
  const last = data[data.length - 1]?.on
  const dipping = lines.filter((l) => l.dips)
  const said = dipping.map((l) =>
    l.low ? `${l.a.name} drops to ${formatWhole(l.low.balance_minor, c)} on ${dayMonth(l.low.on)}, below its ${formatWhole(l.a.buffer_minor, c)} buffer` : `${l.a.name} drops below its ${formatWhole(l.a.buffer_minor, c)} buffer`,
  )
  const rest = dipping.length === 0 ? 'every account stays above its buffer' : dipping.length < lines.length ? 'the rest stay above their buffers' : null
  const summary = `All accounts over ${days} days: ${[...said, ...(rest ? [rest] : [])].join('; ')}`

  return (
    <Card title="All accounts, day by day" action={<SegmentedControl label="Days ahead" options={DAYS.map((d) => ({ value: d, label: `${d} days` }))} value={days} onChange={onDays} />}>
      {data.length < 2 ? (
        <p className="text-sm text-muted">No day-by-day figures for these accounts yet.</p>
      ) : table ? (
        <DataTable
          className="max-h-80 overflow-y-auto"
          caption="All accounts, balance at the end of each day if nothing moves"
          columns={['Day', ...lines.map((l) => l.a.name)]}
          rows={data.map((row) => [longDate(row.on), ...lines.map((l) => (row[l.key] !== undefined ? formatMinor(row[l.key]!, c) : '–'))])}
        />
      ) : (
        <>
          <div role="img" aria-label={summary}>
            <ResponsiveContainer width="100%" height={260} initialDimension={{ width: 640, height: 260 }}>
              <LineChart data={data} margin={{ top: 22, right: 16, left: 8, bottom: 22 }}>
                <XAxis dataKey="on" hide />
                <YAxis hide domain={['dataMin', 'dataMax']} />
                <Tooltip formatter={(v) => formatMinor(Number(v), c)} labelFormatter={(l) => longDate(String(l))} {...tooltipStyle(p)} />
                {lines.map((l) => (
                  <Line key={l.key} type="stepAfter" dataKey={l.key} name={l.a.name} stroke={l.colour} strokeWidth={2.5} strokeDasharray={l.dashed ? '6 5' : undefined} dot={false} isAnimationActive={!reduced} />
                ))}
                {lines.map(
                  (l) =>
                    l.low && (
                      <ReferenceDot
                        key={`low-${l.key}`}
                        x={l.low.on}
                        y={l.low.balance_minor}
                        r={5}
                        fill={p.danger}
                        stroke={p.surface}
                        label={{ value: `${formatWhole(l.low.balance_minor, c)} on ${dayMonth(l.low.on)}`, position: 'bottom', fill: p.danger, fontSize: 12, fontWeight: 600 }}
                      />
                    ),
                )}
              </LineChart>
            </ResponsiveContainer>
            <div className="mx-4 mt-1 flex justify-between text-label text-muted">
              <span>{first && dayMonth(first)}</span>
              <span>{last && dayMonth(last)}</span>
            </div>
          </div>
          <SeriesLegend items={lines.map((l) => ({ label: l.a.name, colour: l.colour, dashed: l.dashed }))} />
        </>
      )}
      <p className="mt-2 text-small text-muted">A projection, not a balance. Each line is the account if nothing moves.</p>
      <TableToggle on={table} onChange={setTable} className="mt-1" />
    </Card>
  )
}
