import { useNavigate } from 'react-router'
import { FlowSankey } from '../../components/flow/FlowSankey'
import { describeTarget, periodWords, shareOf } from '../../components/flow/text'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, EmptyState, ErrorState, MoneyRow, ROW, RowTable, SegmentedControl, Skeleton } from '../../components/ui'
import { addMonths, monthName, monthOf } from '../../lib/dates'
import { formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import type { FlowReport } from '../../types'

export type FlowPeriod = 'latest' | 'previous' | 'year'
export const FLOW_PERIODS: readonly FlowPeriod[] = ['latest', 'previous', 'year']

const GROUP_BAR: Record<string, string> = { housing: 'bg-flow-housing', everyday: 'bg-flow-everyday', saved: 'bg-flow-saved' }
// The compact list of groups: colour mark, name, amount, chevron.
const GROUP_COLUMNS = 'grid-cols-[0.25rem_minmax(0,1fr)_auto_1rem]'

// The address of a node on the Money flow page, for the period this tile shows.
export function flowHref(report: FlowReport, period: FlowPeriod, node?: string, view?: string) {
  const q = new URLSearchParams()
  if (period === 'year') q.set('period', 'year')
  else if (period === 'previous') q.set('end', report.end)
  if (node) q.set('node', node)
  if (view && view !== 'household') q.set('view', view)
  const s = q.toString()
  return `/flow${s ? `?${s}` : ''}`
}

// "Where did last month go?": the whole flow, small. Selecting a band or a node opens Money flow
// at that node. On phones: a bar of the three groups and a list.
export function FlowTile({ period, onPeriod, view, compact }: { period: FlowPeriod; onPeriod: (p: FlowPeriod) => void; view: string; compact?: boolean }) {
  const navigate = useNavigate()
  const viewQ = view === 'household' ? '' : `&view=${encodeURIComponent(view)}`
  const res = useApi<FlowReport>(`/reports/flow?period=${period}${viewQ}`)
  const latest = useApi<FlowReport>(period === 'latest' ? null : `/reports/flow?period=latest${viewQ}`)
  const r = res.data && Array.isArray(res.data.nodes) ? res.data : null
  const newest = period === 'latest' ? r : latest.data
  const latestMonth = newest && newest.months === 1 ? monthOf(newest.end) : null
  const words = r ? periodWords(r) : null
  const c = r?.currency ?? 'GBP'
  const title = r && words ? (r.months === 1 ? `Where ${words.name} went` : 'Where the last 12 months went') : 'Where the money went'
  const options = [
    { value: 'latest' as const, label: latestMonth ? monthName(`${latestMonth}-01`) : 'Latest month' },
    { value: 'previous' as const, label: latestMonth ? monthName(`${addMonths(latestMonth, -1)}-01`) : 'Month before' },
    { value: 'year' as const, label: 'Last 12 months' },
  ]
  const groups = r ? r.nodes.filter((n) => n.column === 1) : []
  const sources = r ? r.nodes.filter((n) => n.column === 0) : []

  return (
    <Card
      title={title}
      subtitle={r && r.total_in_minor > 0 ? (compact ? `${formatWhole(r.total_in_minor, c)} in` : `${formatWhole(r.total_in_minor, c)} came in. Transfers between your own accounts are left out.`) : undefined}
      className="h-full"
    >
      <div aria-busy={res.loading && !r}>
        {res.error && !r && <ErrorState onRetry={res.reload} />}
        {!r && !res.error && <Skeleton className={compact ? 'h-40' : 'h-[410px]'} />}
        {r && r.total_in_minor === 0 && (
          <EmptyState action={{ label: 'Add a statement', href: '/inbox?step=1' }} link={RouterLink}>
            No money in or out recorded for {words?.name ?? 'this period'}.
          </EmptyState>
        )}
        {r && r.total_in_minor > 0 && !compact && (
          <FlowSankey
            nodes={r.nodes}
            links={r.links}
            label={`${title}: ${formatWhole(r.total_in_minor, c)} came in, split between ${groups.map((g) => g.label.toLowerCase()).join(', ')}`}
            height={410}
            rightRoom={180}
            small
            faded={res.loading}
            onSelect={(id) => navigate(flowHref(r, period, id, view))}
            valueText={(n) => (n.column === 1 ? `${formatWhole(n.value_minor, c)}, ${shareOf(n.value_minor, r.total_in_minor)}%` : formatWhole(n.value_minor, c))}
            describe={(t) => describeTarget(t, { nodes: r.nodes, links: r.links, allMinor: r.total_in_minor, currency: c, when: r }, true)}
          />
        )}
        {r && r.total_in_minor > 0 && compact && (
          <>
            {sources.length > 0 && (
              <ul className="mb-3 flex flex-wrap gap-2" aria-label="Where it came from">
                {sources.map((s) => (
                  <li key={s.id} className="rounded-full bg-surface-2 px-2.5 py-0.5 text-small text-ink">
                    {s.label} <span className="figure">{formatWhole(s.value_minor, c)}</span>
                  </li>
                ))}
              </ul>
            )}
            <div aria-hidden="true" className="flex h-3 gap-0.5 overflow-hidden rounded-full">
              {groups.map((g) => (
                <span key={g.id} className={GROUP_BAR[g.group ?? ''] ?? 'bg-flow-source'} style={{ width: `${(g.value_minor * 100) / r.total_in_minor}%` }} />
              ))}
            </div>
            <RowTable columns={GROUP_COLUMNS} className="mt-2 divide-y divide-line">
              {groups.map((g) => (
                <li key={g.id} className={ROW}>
                  <MoneyRow
                    href={flowHref(r, period, g.id, view)}
                    link={RouterLink}
                    marker={<span className={`h-8 w-1 rounded-full ${GROUP_BAR[g.group ?? ''] ?? ''}`} />}
                    title={g.label}
                    secondary={`${shareOf(g.value_minor, r.total_in_minor)}% of money in`}
                    amount={formatWhole(g.value_minor, c)}
                    chevron
                  />
                </li>
              ))}
            </RowTable>
          </>
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        {!compact && <SegmentedControl label="Period" options={options} value={period} onChange={onPeriod} />}
        {r && r.total_in_minor > 0 && (
          <RouterLink href={flowHref(r, period, undefined, view)} className="text-sm font-semibold text-accent hover:underline">
            {compact ? 'See where each group went' : 'Open Money flow'}
          </RouterLink>
        )}
      </div>
    </Card>
  )
}
