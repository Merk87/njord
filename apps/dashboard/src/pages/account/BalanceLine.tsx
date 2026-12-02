import { Area, AreaChart, ReferenceLine, ResponsiveContainer, YAxis } from 'recharts'
import { DataTable, TableToggle, useTableView } from '../../components/charts/TableView'
import { Card } from '../../components/ui'
import { now } from '../../lib/clock'
import { addMonths, isoDate, monthName, monthOf, monthShortYear } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useReducedMotion } from '../../lib/motion'
import { useHousehold } from '../../lib/household'
import { usePalette } from '../../theme'
import type { AccountRow } from '../../types'

// The month-end balances of the last year (the sparkline the server sends), with the buffer when
// the account has one, and the lowest point in words.
export function BalanceLine({ row, buffer, title = 'Balance' }: { row: AccountRow; buffer: number | null; title?: string }) {
  const p = usePalette()
  const { currency } = useHousehold()
  const reduced = useReducedMotion()
  const [table, setTable] = useTableView(`balance-${row.account_id}`)
  const last = monthOf(row.last_as_of ?? isoDate(now()))
  const n = row.sparkline.length
  const sign = row.kind === 'liability' ? -1 : 1
  const points = row.sparkline.map((v, i) => ({ month: addMonths(last, i - (n - 1)), value: v === null ? null : sign * v }))
  const known = points.filter((x): x is { month: string; value: number } => x.value !== null)
  if (known.length < 2) return null
  const lowest = known.reduce((a, b) => (b.value < a.value ? b : a))
  const c = currency // the balances are converted into the general currency
  return (
    <Card title={title} subtitle="12 months">
      {table ? (
        <DataTable caption={`${row.name}, month-end balances`} columns={['Month', 'Balance']} rows={known.map((x) => [monthShortYear(`${x.month}-01`), formatMinor(x.value, c)])} />
      ) : (
        <div role="img" aria-label={`${row.name} over 12 months, lowest ${formatWhole(lowest.value, c)} in ${monthName(`${lowest.month}-01`)}`}>
          <ResponsiveContainer width="100%" height={120} initialDimension={{ width: 320, height: 120 }}>
            <AreaChart data={points} margin={{ top: 6, right: 4, left: 4, bottom: 0 }}>
              <YAxis hide domain={['dataMin', 'dataMax']} />
              {buffer !== null && buffer > 0 && <ReferenceLine y={buffer} stroke={p.warn} strokeDasharray="4 4" ifOverflow="extendDomain" />}
              <Area type="monotone" dataKey="value" stroke={p.assets} strokeWidth={2.5} fill={p.assets} fillOpacity={0.1} connectNulls isAnimationActive={!reduced} />
            </AreaChart>
          </ResponsiveContainer>
          <div className="flex justify-between text-label text-muted">
            <span>{monthName(`${known[0].month}-01`).slice(0, 3)}</span>
            <span>{monthName(`${known[known.length - 1].month}-01`).slice(0, 3)}</span>
          </div>
        </div>
      )}
      <p className="mt-2 text-small text-muted">
        {buffer !== null && buffer > 0 ? `Buffer ${formatWhole(buffer, c)}. ` : ''}Lowest this year: {formatWhole(lowest.value, c)} in {monthName(`${lowest.month}-01`)}.
      </p>
      <TableToggle on={table} onChange={setTable} className="mt-1" />
    </Card>
  )
}
