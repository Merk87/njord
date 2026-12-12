import clsx from 'clsx'
import { useState } from 'react'
import { FlowSankey, type FlowTarget, type FlowTip } from '../../components/flow/FlowSankey'
import { shareOf, vsUsual } from '../../components/flow/text'
import { Card, MoneyRow, ROW, RowTable, Skeleton, Trail, type TrailItem } from '../../components/ui'
import { formatWhole } from '../../lib/money'
import type { FlowDetail, FlowFocus, FlowNode, FlowReport } from '../../types'
import { fillOf } from './LevelList'
import type { Level } from './levels'
import { PaymentsList } from './PaymentsList'

// Money flow on a phone: lists, not a shrunken chart. Every row goes one level deeper; the
// diagram is one tap away in a container that scrolls sideways.
export function CompactFlow({
  level,
  report,
  focus,
  detail,
  trail,
  onTrail,
  onSelect,
  currency: c,
  usualWords,
  categories,
  transactionsHref,
  onChanged,
  payeeLabel,
  describe,
}: {
  level: Level
  report: FlowReport | null
  focus: FlowFocus | null
  detail: FlowDetail | null
  trail: TrailItem[]
  onTrail: (id: string) => void
  onSelect: (id: string) => void
  currency: string
  usualWords: string
  categories: string[]
  transactionsHref: string
  onChanged: () => void
  payeeLabel: string
  describe: (t: FlowTarget) => FlowTip
}) {
  const [diagram, setDiagram] = useState(false)
  if (!report) return <Skeleton className="h-64" />

  if (level === 'all') {
    const sources = report.nodes.filter((n) => n.column === 0)
    const groups = report.nodes.filter((n) => n.column === 1)
    return (
      <>
        <Card>
          <p className="text-sm text-muted">Came in</p>
          <p className="figure-display mt-1 text-[2.5rem] text-ink">{formatWhole(report.total_in_minor, c)}</p>
          <ul className="mt-3 flex flex-wrap gap-2" aria-label="Where it came from">
            {sources.map((s) => (
              <li key={s.id}>
                <button type="button" onClick={() => onSelect(s.id)} className="min-h-11 rounded-full bg-surface-2 px-3 text-small text-ink focus-visible:outline-2 focus-visible:outline-accent">
                  {s.label} <span className="figure">{formatWhole(s.value_minor, c)}</span>
                </button>
              </li>
            ))}
          </ul>
          <Bar nodes={groups} total={report.total_in_minor} />
          <RowTable columns="grid-cols-[0.25rem_minmax(0,1fr)_auto_1rem]" className="mt-2 divide-y divide-line">
            {groups.map((g) => (
              <li key={g.id} className={ROW}>
                <MoneyRow
                  onClick={() => onSelect(g.id)}
                  marker={<span className={clsx('h-8 w-1 rounded-full', fillOf(g.group))} />}
                  title={g.label}
                  secondary={`${shareOf(g.value_minor, report.total_in_minor)}% of money in`}
                  amount={formatWhole(g.value_minor, c)}
                  chevron
                />
              </li>
            ))}
          </RowTable>
        </Card>
        <button type="button" aria-expanded={diagram} onClick={() => setDiagram((v) => !v)} className="mx-auto mt-4 block min-h-11 text-sm font-semibold text-accent">
          {diagram ? 'Hide the flow diagram' : 'See it as a flow diagram'}
        </button>
        {diagram && (
          <div className="mt-2 overflow-x-auto rounded-tile bg-surface p-3">
            <FlowSankey nodes={report.nodes} links={report.links} label="Money flow diagram" minWidth={720} rightRoom={170} small onSelect={onSelect} valueText={(n) => formatWhole(n.value_minor, c)} describe={describe} />
          </div>
        )}
      </>
    )
  }

  const root = focus?.node
  const items: FlowNode[] = !focus ? [] : level === 'group' ? focus.nodes.filter((n) => n.column === 2) : level === 'source' ? focus.nodes.filter((n) => n.column === 1) : focus.nodes.filter((n) => n.column === 3)
  const counts = new Map((detail?.payees ?? []).map((p) => [p.payee, p.count]))
  const value = trail[trail.length - 1].value_minor
  return (
    <>
      <Trail items={trail} currency={c} onSelect={onTrail} className="-mt-2 mb-3" />
      {level === 'payee' ? (
        detail ? (
          <PaymentsList title={`Payments to ${payeeLabel}`} detail={detail} categories={categories} currency={c} transactionsHref={transactionsHref} onChanged={onChanged} compact />
        ) : (
          <Skeleton className="h-64" />
        )
      ) : !focus || !root ? (
        <Skeleton className="h-64" />
      ) : (
        <Card>
          <p className="figure-display text-[2.5rem] text-ink">{formatWhole(value, c)}</p>
          <p className="mt-1 text-sm text-muted">
            {shareOf(value, focus.all_minor ?? report.total_in_minor)}% of money in{detail ? `, ${detail.count} ${detail.count === 1 ? 'payment' : 'payments'}` : ''}
          </p>
          <Bar nodes={items} total={root.value_minor} />
          <RowTable columns="grid-cols-[minmax(0,1fr)_auto_1rem]" className="mt-2 divide-y divide-line">
            {items.map((n) => {
              const u = vsUsual(n, c, usualWords)
              const count = counts.get(n.label)
              return (
                <li key={n.id} className={ROW}>
                  <MoneyRow
                    onClick={() => onSelect(n.id)}
                    title={<span className="font-semibold">{n.label}</span>}
                    secondary={
                      u ? (
                        <span className={u.tone === 'danger' ? 'text-danger' : u.tone === 'ok' ? 'text-ok' : 'text-muted'}>{u.short}</span>
                      ) : count !== undefined ? (
                        `${count} ${count === 1 ? 'payment' : 'payments'}`
                      ) : undefined
                    }
                    amount={formatWhole(n.value_minor, c)}
                    chevron
                  />
                </li>
              )
            })}
          </RowTable>
        </Card>
      )}
    </>
  )
}

function Bar({ nodes, total }: { nodes: FlowNode[]; total: number }) {
  if (total <= 0) return null
  return (
    <div aria-hidden="true" className="mt-3 flex h-3 gap-0.5 overflow-hidden rounded-full">
      {nodes.map((n) => (
        <span key={n.id} className={fillOf(n.group)} style={{ width: `${(n.value_minor * 100) / total}%` }} />
      ))}
    </div>
  )
}
