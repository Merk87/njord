import clsx from 'clsx'
import { shareOf, vsUsual } from '../../components/flow/text'
import { Meter, ROW, RowTable } from '../../components/ui'
import { formatWhole } from '../../lib/money'
import type { FlowDetail, FlowNode } from '../../types'

const FILL: Record<string, string> = { housing: 'bg-flow-housing', everyday: 'bg-flow-everyday', saved: 'bg-flow-saved' }
export const fillOf = (g: string | null) => (g ? (FILL[g] ?? 'bg-flow-source') : 'bg-flow-source')

export interface ListRow {
  node: FlowNode
  count?: number
}

// The list beside the chart: what is inside the current level, in the same order and colours. It
// stays in step with the chart: pointing at or focusing a row lights its band, and selecting a row
// is the same as selecting the node.
export function LevelList({
  title,
  subtitle,
  rows,
  parentValue,
  currency,
  usualWords,
  highlight,
  onHover,
  onSelect,
  footer,
  selectedId,
}: {
  title: string
  subtitle?: string
  rows: ListRow[]
  parentValue: number
  currency: string
  usualWords: string
  highlight: string | null
  onHover: (id: string | null) => void
  onSelect: (node: FlowNode) => void
  footer?: string
  selectedId?: string | null
}) {
  return (
    <section aria-label={title} className="rounded-tile-compact bg-surface p-tile-compact shadow-tile medium:rounded-tile medium:px-6 medium:py-5.5">
      <h2 className="text-heading font-semibold text-ink">
        {title}
        {subtitle && <span className="ml-2 text-small font-normal text-muted">{subtitle}</span>}
      </h2>
      {/* The name, its share and its bar share the first column, the amount the second: one width
          for every row, so the bars all end at the same place. */}
      <RowTable columns="grid-cols-[minmax(0,1fr)_auto]" className="mt-3 divide-y divide-line">
        {rows.map(({ node, count }) => {
          const share = shareOf(node.value_minor, parentValue)
          const usual = vsUsual(node, currency, usualWords)
          const lit = highlight === node.id || selectedId === node.id
          return (
            <li key={node.id} className={ROW}>
              <button
                type="button"
                onClick={() => onSelect(node)}
                onMouseEnter={() => onHover(node.id)}
                onMouseLeave={() => onHover(null)}
                onFocus={() => onHover(node.id)}
                onBlur={() => onHover(null)}
                aria-current={selectedId === node.id ? 'true' : undefined}
                className={clsx(
                  ROW,
                  '-mx-2 items-center gap-y-1.5 rounded-control px-2 py-2.5 text-left',
                  'focus-visible:outline-2 focus-visible:outline-accent',
                  lit ? 'bg-surface-2' : 'hover:bg-surface-2',
                )}
              >
                <span className="flex min-w-0 items-baseline justify-between gap-2 text-sm">
                  <span className="truncate text-ink">{node.label}</span>
                  <span className="shrink-0 text-small text-muted">
                    {count !== undefined ? `${count} ${count === 1 ? 'payment' : 'payments'}, ` : ''}
                    {share}%
                  </span>
                </span>
                <span className="figure row-span-2 text-right text-sm text-ink">
                  {formatWhole(node.value_minor, currency)}
                  {usual && usual.tone !== 'muted' && (
                    <span className={clsx('block text-label font-normal', usual.tone === 'danger' ? 'text-danger' : 'text-ok')}>{usual.short}</span>
                  )}
                </span>
                <Meter label={node.label} value={node.value_minor} max={parentValue} valueText={`${formatWhole(node.value_minor, currency)}, ${share}%`} fillClassName={fillOf(node.group)} />
              </button>
            </li>
          )
        })}
      </RowTable>
      {footer && <p className="mt-3 text-small text-muted">{footer}</p>}
    </section>
  )
}

// Counts by payee from the detail endpoint, to put beside the payee nodes.
export function payeeCounts(detail: FlowDetail | null): Map<string, number> {
  return new Map((detail?.payees ?? []).map((p) => [p.payee, p.count]))
}
