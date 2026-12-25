import { dayMonth, longDate } from '../../lib/dates'
import { exponentOf, formatMinor } from '../../lib/money'
import type { Holding, MarketLot } from '../../types'
import { Badge, ConfirmDelete } from '../ui'
import { Stat, StatGrid } from './Stat'
import TrackerChart from './TrackerChart'

// A quote as the service gives it: the currency's own decimals at least (two for pounds, none for
// yen), more when the price has them.
export const quote = (text: string, currency: string) => {
  const exp = exponentOf(currency)
  const [whole, frac = ''] = text.split('.')
  const digits = frac.padEnd(exp, '0')
  const base = formatMinor(Number(whole + digits.slice(0, exp)), currency)
  const extra = digits.slice(exp).replace(/0+$/, '')
  return extra ? `${base}${exp === 0 ? '.' : ''}${extra}` : base
}

// The price as minor units for a chart axis (rounded: a chart never needs the exact figure).
const quoteMinor = (text: string, currency: string) => Math.round(Number(text) * 10 ** exponentOf(currency))

const signed = (minor: number, currency: string) => formatMinor(minor, currency, { sign: true })
const tone = (n: number) => (n > 0 ? 'ok' : n < 0 ? 'danger' : undefined)

function LotsTable({ h, onDelete }: { h: Holding; onDelete: (id: number) => void }) {
  return (
    <div className="overflow-x-auto">
      <table aria-label={`Lots of ${h.ticker}`} className="w-full min-w-[34rem] text-left text-sm tabular-nums">
        <thead>
          <tr className="text-small text-muted">
            <th scope="col" className="py-1.5 pr-4 font-medium">Date</th>
            <th scope="col" className="py-1.5 pr-4 font-medium">Status</th>
            <th scope="col" className="py-1.5 pr-4 text-right font-medium">Shares</th>
            <th scope="col" className="py-1.5 pr-4 text-right font-medium">Price</th>
            <th scope="col" className="py-1.5 pr-4 text-right font-medium">Grant price</th>
            <th scope="col" className="py-1.5 pr-4 text-right font-medium">Worth now</th>
            <th scope="col" className="py-1.5"><span className="sr-only">Remove</span></th>
          </tr>
        </thead>
        <tbody>
          {h.lots.map((l: MarketLot) => {
            const sold = l.shares.startsWith('-')
            return (
              <tr key={l.id} className="border-t border-line">
                <td className="py-1.5 pr-4 whitespace-nowrap">{longDate(l.on)}</td>
                <td className="py-1.5 pr-4"><Badge tone={sold ? 'neutral' : l.vested ? 'ok' : 'warn'}>{sold ? 'Sold' : l.vested ? 'Vested' : 'Unvested'}</Badge></td>
                <td className="py-1.5 pr-4 text-right">{sold ? l.shares : `+${l.shares}`}</td>
                <td className="py-1.5 pr-4 text-right text-muted">{l.price ? quote(l.price, h.currency) : l.vested ? 'close of the day' : '–'}</td>
                <td className="py-1.5 pr-4 text-right text-muted">{l.grant_price ? quote(l.grant_price, h.currency) : '–'}</td>
                <td className="py-1.5 pr-4 text-right">{l.value_minor === null ? '–' : formatMinor(l.value_minor, h.currency)}</td>
                <td className="py-1.5 text-right">
                  <ConfirmDelete label={`Remove the ${l.shares} shares of ${longDate(l.on)}`} onConfirm={() => onDelete(l.id)} />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

// `reporting` is the general currency the answer's converted figures are in.
export default function HoldingCard({ h, reporting, onDelete }: { h: Holding; reporting: string; onDelete: (id: number) => void }) {
  const owned = Number(h.shares) > 0
  const rsu = h.kind === 'rsu'
  const converted = h.currency !== reporting && h.value_reporting_minor !== null
  const worth = converted ? formatMinor(h.value_reporting_minor as number, reporting) : formatMinor(h.value_minor, h.currency)
  const next = h.upcoming[0]
  const unvestedWorth = h.unvested_value_reporting_minor !== null && h.currency !== reporting ? formatMinor(h.unvested_value_reporting_minor, reporting) : formatMinor(h.unvested_value_minor, h.currency)
  const gain = h.gain_reporting_minor ?? h.gain_minor
  const gainCurrency = h.gain_reporting_minor !== null ? reporting : h.currency

  // With nothing owned yet a value chart would be a flat zero: draw the share price instead.
  const points = owned
    ? h.series.map((p) => ({ date: p.date, value: p.value_reporting_minor ?? p.value_minor, note: `${quote(p.price, h.currency)} a share` }))
    : h.series.map((p) => ({ date: p.date, value: quoteMinor(p.price, h.currency), note: '' }))
  const chartCurrency = owned ? (converted || h.currency === reporting ? reporting : h.currency) : h.currency

  return (
    <section aria-label={h.ticker} className="min-w-0 rounded-tile-compact bg-surface p-tile-compact shadow-tile medium:rounded-tile medium:px-6 medium:py-5">
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <div>
          <h3 className="flex items-center gap-2 text-base font-semibold text-ink">
            {h.ticker}
            <Badge tone={rsu ? 'warn' : 'neutral'}>{rsu ? 'RSU' : 'Open market'}</Badge>
          </h3>
          <p className="text-label text-muted">{h.account_name}</p>
        </div>
        <p className="text-right text-sm text-muted">
          <span className="text-lg font-semibold text-ink">{quote(h.price, h.currency)}</span>
          <br />
          {`a share, ${dayMonth(h.price_on)}`}
        </p>
      </header>

      <StatGrid className="mt-4">
        {owned ? (
          <Stat label="You own" value={worth} hint={`${h.shares} shares${converted ? ` · ${formatMinor(h.value_minor, h.currency)}` : ''}`} />
        ) : (
          <Stat label="You own" value="Nothing yet" hint={rsu ? 'No block has vested' : 'No shares'} />
        )}
        {Number(h.unvested_shares) > 0 && (
          <Stat label="Still to vest" value={unvestedWorth} hint={`${h.unvested_shares} shares${next ? ` · next ${dayMonth(next.on)}` : ''} · not in net worth`} />
        )}
        {owned && gain !== null && (
          <Stat label="Gain on what you own" value={signed(gain, gainCurrency)} tone={tone(gain)} hint={h.cost_minor !== null ? `Paid ${h.cost_reporting_minor !== null ? formatMinor(h.cost_reporting_minor, reporting) : formatMinor(h.cost_minor, h.currency)}${h.gain_reporting_minor !== null ? ' at each day’s rate' : ''}` : undefined} />
        )}
        {owned && h.cost_minor === null && <Stat label="Cost unknown" value="–" hint="A lot has no price and no close for its day" />}
        {h.grant_gain_minor !== null && (
          <Stat label="Package vs grant price" value={signed(h.grant_gain_minor, h.currency)} tone={tone(h.grant_gain_minor)} hint="(Latest price − grant price per share) × shares, over every lot with a grant price" />
        )}
      </StatGrid>
      {h.cost_estimated && owned && <p className="mt-2 text-label text-muted">Where no price was entered, the cost uses the closing price of that day.</p>}

      {points.length > 1 && (
        <div className="mt-4">
          <h4 className="mb-1 text-small font-medium text-muted">{owned ? `What you own, in ${chartCurrency}` : 'Share price'}</h4>
          <TrackerChart points={points} currency={chartCurrency} label={owned ? `Value of ${h.ticker}` : `Price of ${h.ticker}`} />
        </div>
      )}

      <details className="mt-3 text-sm" open={Number(h.unvested_shares) > 0 && h.lots.length <= 8}>
        <summary className="cursor-pointer text-muted hover:text-ink">{rsu ? `Vesting schedule (${h.lots.length} ${h.lots.length === 1 ? 'lot' : 'lots'})` : `Lots (${h.lots.length})`}</summary>
        <div className="mt-2"><LotsTable h={h} onDelete={onDelete} /></div>
      </details>
    </section>
  )
}
