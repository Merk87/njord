import clsx from 'clsx'

const money = (n: number, currency: string, signed = false) =>
  new Intl.NumberFormat('en-GB', { style: 'currency', currency, maximumFractionDigits: 0, signDisplay: signed ? 'exceptZero' : 'auto' }).format(n)

// The headline tile of the Overview. Every figure comes from the backend; this only formats them.
export function NetWorth({
  value,
  currency = 'GBP',
  date,
  change,
  changeYear,
  series = [],
  split,
  className,
}: {
  value: number
  currency?: string
  date: string
  change: number
  changeYear?: number
  series?: readonly { label: string; value: number }[]
  split?: { assets: number; owed: number; liquid: number }
  className?: string
}) {
  const w = 320
  const h = 72
  const vals = series.map((p) => p.value)
  const min = Math.min(...vals)
  const max = Math.max(...vals)
  const x = (i: number) => (series.length < 2 ? 0 : (i / (series.length - 1)) * w)
  const y = (v: number) => (max === min ? h / 2 : 4 + (1 - (v - min) / (max - min)) * (h - 8))
  const line = series.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')
  return (
    <section className={clsx('rounded-[20px] bg-surface px-[18px] py-[18px] shadow-tile medium:rounded-tile medium:px-6 medium:py-5.5', className)} aria-label="Net worth">
      <p className="text-sm text-muted">Net worth on {date}</p>
      <p className="figure-display mt-1 text-[3rem] text-ink medium:text-display">{money(value, currency)}</p>
      <div className="mt-3 flex flex-wrap gap-2 text-sm">
        <span className={clsx('figure rounded-full bg-surface-2 px-2.5 py-0.5', change >= 0 ? 'text-ok' : 'text-danger')}>
          {money(change, currency, true)} since last month
        </span>
        {changeYear !== undefined && (
          <span className="figure rounded-full bg-surface-2 px-2.5 py-0.5 text-muted">{money(changeYear, currency, true)} in 12 months</span>
        )}
      </div>
      {series.length > 1 && (
        <figure className="mt-4">
          <svg viewBox={`0 0 ${w} ${h}`} className="h-[72px] w-full overflow-visible" preserveAspectRatio="none" role="img" aria-label={`Net worth over ${series.length} months`}>
            <path d={`${line} L${w},${h} L0,${h} Z`} className="fill-assets/10" />
            <path d={line} fill="none" className="stroke-assets" strokeWidth="2.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
          </svg>
          <figcaption className="mt-1 flex justify-between text-label text-muted">
            <span>{series[0].label}</span>
            <span>{series[series.length - 1].label}</span>
          </figcaption>
        </figure>
      )}
      {split && (
        <dl className="mt-4 grid grid-cols-3 gap-3 border-t border-line pt-4">
          {(
            [
              ['Assets', split.assets],
              ['Owed', split.owed],
              ['Liquid', split.liquid],
            ] as const
          ).map(([k, v]) => (
            <div key={k}>
              <dt className="text-[13px] text-muted">{k}</dt>
              <dd className="figure text-ink">{money(v, currency)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  )
}
