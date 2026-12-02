import { radius, shadow } from '../../design-tokens'
import { longDate } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import type { Palette } from '../../lib/palette'
import type { SeriesPoint } from '../../types'

export const CHART_HEIGHT = 260
export const INITIAL = { width: 640, height: CHART_HEIGHT }

// Every chart tooltip floats the same way: surface, control radius, the float shadow, no border.
export const tooltipStyle = (p: Palette) => ({
  contentStyle: { background: p.surface, border: 'none', borderRadius: radius.control, boxShadow: shadow.float, color: p.ink },
  labelStyle: { color: p.muted },
  itemStyle: { color: p.ink },
})

// Tooltip rows in a fixed order (Recharts orders them by how the chart happened to draw them).
export const byOrder = (names: string[]) => (item: { name?: unknown }) => {
  const i = names.indexOf(String(item.name))
  return i === -1 ? names.length : i
}

export const money = (currency: string) => (value: unknown) => formatMinor(Number(value), currency)

// Display only: drop points before any data existed so the axis starts where history does.
export function trimLeadingEmpty(series: SeriesPoint[]): SeriesPoint[] {
  const first = series.findIndex((p) => p.assets !== 0 || p.liabilities !== 0)
  return first <= 0 ? series : series.slice(first)
}

export type Quality = 'estimated' | 'incomplete' | ''
export const qualityOf = (p: SeriesPoint): Quality => (p.partial ? 'incomplete' : p.estimated ? 'estimated' : '')

export function dataQualityNote(series: SeriesPoint[], format: (iso: string) => string = longDate, estimatedAccounts: string[] = []): string | null {
  const last = (kind: 'estimated' | 'incomplete') => [...series].reverse().find((p) => qualityOf(p) === kind)?.date
  const est = last('estimated')
  const inc = last('incomplete')
  if (!est && !inc) return null
  const biggest = Math.max(0, ...series.filter((p) => qualityOf(p) === 'estimated').map((p) => p.estimated_bp ?? 0))
  const parts = [
    est ? `Estimated until ${format(est)}${biggest > 0 ? `: up to ${Math.round(biggest / 100)}% of the value in those months is reconstructed` : ''}` : null,
    inc ? `Incomplete until ${format(inc)}` : null,
  ].filter(Boolean)
  const who =
    est && estimatedAccounts.length > 0
      ? ` ${estimatedAccounts.length} account${estimatedAccounts.length === 1 ? '' : 's'} only ${estimatedAccounts.length === 1 ? 'has' : 'have'} a start value and the latest balance, so the months between are interpolated: ${estimatedAccounts.join(', ')}.`
      : ''
  return `${parts.join('. ')}.${who} The table view marks those months; real balances replace estimates as you enter them.`
}
