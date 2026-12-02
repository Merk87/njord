import clsx from 'clsx'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, EmptyState, ErrorState, Meter, SkeletonRows } from '../../components/ui'
import { monthName } from '../../lib/dates'
import { formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import type { AgainstUsual, SpendingReport } from '../../types'

const ROWS = 6

// One row per category: this month as a bar, the usual month as a tick, the difference in words.
export function UsualRows({ data, currency, rows = ROWS }: { data: AgainstUsual; currency: string; rows?: number }) {
  const shown = data.categories.slice(0, rows)
  const max = Math.max(1, ...shown.map((c) => Math.max(c.spending_minor, c.usual_minor ?? 0)))
  return (
    <ul className="space-y-2.5">
      {shown.map((c) => {
        const diff = c.usual_minor === null ? null : c.spending_minor - c.usual_minor
        const words = diff === null ? 'no usual yet' : formatWhole(diff, currency) === formatWhole(0, currency) ? 'as usual' : `${formatWhole(diff, currency, { sign: true })} vs usual`
        const valueText = `${formatWhole(c.spending_minor, currency)}${diff === null ? '' : `, ${words}`}`
        return (
          <li key={c.category} className="grid grid-cols-[minmax(0,7rem)_1fr_auto_5.5rem] items-center gap-3 text-sm">
            <span className="truncate text-ink">{c.category}</span>
            <Meter
              label={c.category}
              value={c.spending_minor}
              max={max}
              usual={c.usual_minor}
              valueText={valueText}
              fillClassName={diff !== null && diff > 0 ? 'bg-flow-everyday' : 'bg-flow-everyday/50'}
            />
            <span className="figure text-right text-ink">{formatWhole(c.spending_minor, currency)}</span>
            <span className={clsx('text-right text-[13px]', diff === null || words === 'as usual' ? 'text-muted' : diff > 0 ? 'text-danger' : 'text-ok')}>{words}</span>
          </li>
        )
      })}
    </ul>
  )
}

// "Was this month unusual?": each category against the median of the previous six complete months.
export function SpendingUsualTile({ view }: { view: string }) {
  const viewQ = view === 'household' ? '' : `&view=${encodeURIComponent(view)}`
  const res = useApi<SpendingReport>(`/reports/spending?months=7${viewQ}`)
  const report = res.data && Array.isArray(res.data.months) ? res.data : null
  const usual = report?.against_usual
  return (
    <Card
      title="Spending against a usual month"
      subtitle={usual ? `${monthName(`${usual.month}-01`)}. The line is your usual month` : 'The line is your usual month'}
      action={
        <RouterLink href="/transactions/spending" className="text-sm font-semibold text-accent hover:underline">
          Spending
        </RouterLink>
      }
      className="h-full"
    >
      <div aria-busy={res.loading && !report}>
        {res.error && !report && <ErrorState onRetry={res.reload} />}
        {!report && !res.error && <SkeletonRows rows={ROWS} />}
        {report && (!usual || usual.categories.length === 0) && (
          <EmptyState action={{ label: 'Add a statement', href: '/inbox?step=1' }} link={RouterLink}>
            No spending to compare yet.
          </EmptyState>
        )}
        {report && usual && usual.categories.length > 0 && <UsualRows data={usual} currency={report.currency} />}
      </div>
    </Card>
  )
}
