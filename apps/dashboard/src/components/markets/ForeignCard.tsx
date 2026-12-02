import { longDate } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import type { ForeignCash } from '../../types'
import { Badge } from '../ui'
import { Stat, StatGrid } from './Stat'
import TrackerChart from './TrackerChart'

export default function ForeignCard({ f }: { f: ForeignCash }) {
  const effect = f.fx_effect_minor
  const points = f.series.map((p) => ({ date: p.date, value: p.gbp_minor ?? 0, note: `${formatMinor(p.native_minor, f.currency)}${p.rate ? ` at ${p.rate}` : ''}` }))
  return (
    <section aria-label={f.name} className="min-w-0 rounded-tile-compact bg-surface p-tile-compact shadow-tile medium:rounded-tile medium:px-6 medium:py-5">
      <header className="flex items-center gap-2">
        <h3 className="text-base font-semibold text-ink">{f.name}</h3>
        <Badge>{f.currency}</Badge>
      </header>
      <StatGrid className="mt-4">
        <Stat label={`Balance in ${f.currency}`} value={formatMinor(f.native_minor, f.currency)} />
        <Stat label="Worth in pounds" value={f.gbp_minor === null ? 'No rate yet' : formatMinor(f.gbp_minor, 'GBP')} hint={f.rate ? `${f.currency} to GBP at ${f.rate}` : undefined} />
        {effect !== null && (
          <Stat label={`Rate effect since ${longDate(f.since)}`} value={formatMinor(effect, 'GBP', { sign: true })} tone={effect > 0 ? 'ok' : effect < 0 ? 'danger' : undefined} hint="What the exchange rate alone moved it" />
        )}
      </StatGrid>
      <div className="mt-4">
        <h4 className="mb-1 text-small font-medium text-muted">Worth in pounds, day by day</h4>
        <TrackerChart points={points} currency="GBP" label={`Value of ${f.name} in pounds`} />
      </div>
    </section>
  )
}
