import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { dayMonth, longDate } from '../../lib/dates'
import { formatAxis, formatMinor } from '../../lib/money'
import { usePalette } from '../../theme'
import { CHART_HEIGHT, INITIAL, tooltipStyle } from '../charts/common'

export interface TrackerPoint {
  date: string
  value: number // minor units of the currency the chart is drawn in
  note: string // what to say beside the value in the tooltip
}

// One series, so no legend: the card title names it. The line is 2px, the grid a hairline.
export default function TrackerChart({ points, currency, label }: { points: TrackerPoint[]; currency: string; label: string }) {
  const p = usePalette()
  return (
    <div role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height={CHART_HEIGHT - 40} initialDimension={INITIAL}>
        <LineChart data={points} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid stroke={p.line} vertical={false} />
          <XAxis dataKey="date" tickFormatter={dayMonth} stroke={p.muted} tick={{ fill: p.muted, fontSize: 12 }} minTickGap={32} />
          <YAxis domain={['auto', 'auto']} tickFormatter={(v) => formatAxis(Number(v))} stroke={p.muted} tick={{ fill: p.muted, fontSize: 12 }} width={56} />
          <Tooltip
            labelFormatter={(l) => longDate(String(l))}
            formatter={(v, _n, item) => [`${formatMinor(Number(v), currency)}  ${(item.payload as TrackerPoint).note}`, label]}
            {...tooltipStyle(p)}
          />
          <Line dataKey="value" name={label} stroke={p.accent} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" dot={false} isAnimationActive={false} activeDot={{ r: 5, fill: p.accent, stroke: p.surface, strokeWidth: 2 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
