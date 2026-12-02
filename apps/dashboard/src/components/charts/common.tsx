import { longDate } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import type { Palette } from '../../lib/palette'
import type { SeriesPoint } from '../../types'

export const CHART_HEIGHT = 260
export const INITIAL = { width: 640, height: CHART_HEIGHT }

export const tooltipStyle = (p: Palette) => ({
  contentStyle: { background: p.surface, border: `1px solid ${p.line}`, borderRadius: 6, color: p.ink },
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

// Runs of consecutive points that are not plain real data, each reaching the next point so a
// run of a single month still has width.
export function qualityBands(series: SeriesPoint[]): { from: string; to: string; kind: 'estimated' | 'incomplete' }[] {
  const bands: { from: string; to: string; kind: 'estimated' | 'incomplete' }[] = []
  let i = 0
  while (i < series.length) {
    const kind = qualityOf(series[i])
    if (!kind) { i += 1; continue }
    let j = i
    while (j + 1 < series.length && qualityOf(series[j + 1]) === kind) j += 1
    bands.push({ from: series[i].date, to: series[Math.min(j + 1, series.length - 1)].date, kind })
    i = j + 1
  }
  return bands
}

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
  return `${parts.join('. ')}.${who} Amber areas are reconstructed estimates and grey areas are months where some accounts had no balance yet; real balances replace estimates as you enter them.`
}
