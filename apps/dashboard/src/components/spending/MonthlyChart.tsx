import { Bar, CartesianGrid, Cell, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { shortDate } from '../../lib/dates'
import { formatAxis } from '../../lib/money'
import { usePalette } from '../../theme'
import type { SpendingReport } from '../../types'
import { CHART_HEIGHT, INITIAL, byOrder, money, tooltipStyle } from '../charts/common'
import SeriesLegend from '../charts/SeriesLegend'

export const monthLabel = (month: string) => shortDate(`${month}-01`)

// Money in and out for every month, with what was left as a marker. Months whose statements are
// not all there are drawn faint: they are not real totals.
export default function MonthlyChart({ report }: { report: SpendingReport }) {
  const p = usePalette()
  // Money in is where money comes from (the flow chart's source colour); money out is the everyday
  // spending colour. Both come from the palette, so light and dark stay in step.
  const c = { moneyIn: p.flowSource, moneyOut: p.flowEveryday }
  const partial = new Set(report.partial_months)
  const data = report.months
    .filter((m) => m.income_minor || m.spending_minor)
    .map((m) => ({ label: monthLabel(m.month), income: m.income_minor, spending: m.spending_minor, net: m.net_minor, partial: partial.has(m.month) }))
  const faint = (d: { partial: boolean }) => (d.partial ? 0.4 : 1)
  return (
    <div>
      <ResponsiveContainer width="100%" height={CHART_HEIGHT} initialDimension={INITIAL}>
        <ComposedChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }} barGap={2}>
          <CartesianGrid stroke={p.line} vertical={false} />
          <XAxis dataKey="label" stroke={p.muted} tick={{ fill: p.muted, fontSize: 12 }} />
          <YAxis tickFormatter={(v) => formatAxis(Number(v))} stroke={p.muted} tick={{ fill: p.muted, fontSize: 12 }} width={56} />
          <ReferenceLine y={0} stroke={p.muted} />
          <Tooltip cursor={{ fill: p.surface2, fillOpacity: 0.6 }} formatter={money(report.currency)} itemSorter={byOrder(['In', 'Out', 'Net'])} {...tooltipStyle(p)} />
          <Bar dataKey="income" name="In" fill={c.moneyIn} maxBarSize={24} radius={[4, 4, 0, 0]}>
            {data.map((d) => <Cell key={d.label} fill={c.moneyIn} fillOpacity={faint(d)} />)}
          </Bar>
          <Bar dataKey="spending" name="Out" fill={c.moneyOut} maxBarSize={24} radius={[4, 4, 0, 0]}>
            {data.map((d) => <Cell key={d.label} fill={c.moneyOut} fillOpacity={faint(d)} />)}
          </Bar>
          <Line dataKey="net" name="Net" stroke={p.ink} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" dot={{ r: 4, fill: p.ink, stroke: p.surface, strokeWidth: 2 }} activeDot={{ r: 6, fill: p.ink, stroke: p.surface, strokeWidth: 2 }} />
        </ComposedChart>
      </ResponsiveContainer>
      <SeriesLegend
        items={[
          { label: 'In', colour: c.moneyIn, area: true, solid: true },
          { label: 'Out', colour: c.moneyOut, area: true, solid: true },
          { label: 'Net (in minus out)', colour: p.ink },
          ...(partial.size ? [{ label: 'Faint: month still incomplete', colour: p.muted, area: true }] : []),
        ]}
      />
    </div>
  )
}
