import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { DataTable, TableToggle, useTableView } from '../../components/charts/TableView'
import { FlowSankey } from '../../components/flow/FlowSankey'
import { describeTarget, periodWords, shareOf, vsUsual } from '../../components/flow/text'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, EmptyState, ErrorState, PeriodBar, Skeleton, Trail, type PeriodMode, type TrailItem } from '../../components/ui'
import { addMonths, monthEnd, monthOf, monthYear } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { isWide, usePersonView, useQueryState, useSizeClass } from '../../lib/useUrlState'
import type { CategorySuggestions, FlowDetail, FlowFocus, FlowNode, FlowReport } from '../../types'
import { CompactFlow } from './CompactFlow'
import { LevelList, payeeCounts } from './LevelList'
import { labelOfId, levelOf, parentOf, payeeNodeId, payeeOf, tableRows } from './levels'
import { PaymentsList } from './PaymentsList'

const ISO = /^\d{4}-\d{2}-\d{2}$/
const HINT = 'Select a node or band to follow it. Arrow keys move between nodes, Enter follows, Escape goes back.'

// Where a month's (or the last twelve months') money came from and went, down to single payments.
// Every level has an address: ?period=month|year&end=YYYY-MM-DD&node=<id>&payee=<name>&view=.
export default function MoneyFlow() {
  const size = useSizeClass()
  const wide = isWide(size)
  const { get, set } = useQueryState()
  const { search } = useLocation()
  const [view] = usePersonView()
  const node = get('node')
  const payee = node?.startsWith('dst:') ? get('payee') : null
  const mode: PeriodMode = get('period') === 'year' ? 'year' : 'month'
  const endParam = get('end')
  const end = endParam && ISO.test(endParam) ? endParam : null
  const level = levelOf(node, payee)

  const base = new URLSearchParams({ period: mode === 'year' ? 'year' : 'latest' })
  if (end) base.set('end', end)
  if (view !== 'household') base.set('view', view)
  const q = base.toString()
  const report = useApi<FlowReport>(`/reports/flow?${q}`)
  const newest = useApi<FlowReport>(end || mode === 'year' ? `/reports/flow?period=latest${view !== 'household' ? `&view=${encodeURIComponent(view)}` : ''}` : null)
  const focusPath = node ? `/reports/flow/focus?node=${encodeURIComponent(node)}&${q}` : null
  const focus = useApi<FlowFocus>(focusPath)
  const detailPath = node ? `/reports/flow/detail?node=${encodeURIComponent(node)}&${q}${payee ? `&payee=${encodeURIComponent(payee)}` : ''}` : null
  const detail = useApi<FlowDetail>(detailPath)
  const categories = useApi<CategorySuggestions>(level === 'payee' ? '/categories/suggestions' : null)

  const r = report.data && Array.isArray(report.data.nodes) ? report.data : null
  const f = focus.data && node && focus.data.node?.id === node ? focus.data : null
  const d = detail.data && node && detail.data.node?.id === node ? detail.data : null
  const latestReport = end || mode === 'year' ? newest.data : r
  const c = r?.currency ?? 'GBP'
  const words = r ? periodWords(r) : null

  // The chart keeps the level it last drew, faint, until the next one arrives (no layout jump).
  const graph = level === 'all' ? r : f
  const drawn = useRef<FlowReport | null>(null)
  if (graph) drawn.current = graph
  const shown = graph ?? drawn.current
  const loading = !graph && !!shown

  // A level that does not exist in the chosen period falls back to its nearest parent, with a note.
  const [note, setNote] = useState<{ text: string; subject: string; at: string } | null>(null)
  useEffect(() => {
    if (!node || focus.status !== 404 || focus.source !== focusPath || !r) return
    const up = parentOf(node, null)
    const subject = note && note.at === search ? note.subject : labelOfId(node)
    const target = new URLSearchParams(search)
    if (up.node) target.set('node', up.node)
    else target.delete('node')
    target.delete('payee')
    setNote({ text: `Nothing for ${subject} in ${periodWords(r).name}, showing ${up.node ? labelOfId(up.node) : 'all money'}.`, subject, at: `?${target}` })
    set({ node: up.node, payee: null }, 'replace')
    // react to a failed level only
  }, [focus.status, focus.source, node, r])
  useEffect(() => {
    if (!payee || !node || !d || !r || detail.loading || detail.source !== detailPath || d.count > 0) return
    const target = new URLSearchParams(search)
    target.delete('payee')
    setNote({ text: `Nothing for ${payee} in ${periodWords(r).name}, showing ${labelOfId(node)}.`, subject: payee, at: `?${target}` })
    set({ payee: null }, 'replace')
  }, [d, payee, node, r, detail.loading, detail.source])
  const noteText = note && note.at === search ? note.text : null

  // Navigation between levels: each one is an address, so Back undoes it.
  const go = (next: { node: string | null; payee: string | null }) => set({ node: next.node, payee: next.payee })
  const follow = (id: string) => {
    if (id.startsWith('pay:') && node?.startsWith('dst:')) go({ node, payee: payeeOf(node, id) })
    else go({ node: id, payee: null })
  }
  const up = () => go(parentOf(node, payee))

  // Period: previous and next month (next stops at the newest month), Month or Last 12 months.
  const month = r ? monthOf(r.end) : null
  const newestMonth = latestReport ? monthOf(latestReport.end) : null
  const shift = (n: number) => {
    if (!month) return
    const target = addMonths(month, n)
    set({ end: newestMonth && target >= newestMonth && mode === 'month' ? null : monthEnd(target) })
  }
  const canNext = !!month && !!newestMonth && (mode === 'month' ? month < newestMonth : !!end)
  const periodLabel = r ? (mode === 'year' ? `12 months to ${monthYear(r.end)}` : monthYear(r.end)) : ''

  // The trail: All money › group › category › payee, each with its total.
  const all = f?.all_minor ?? r?.total_in_minor ?? 0
  const trail: TrailItem[] = [{ id: '', label: 'All money', value_minor: all }]
  for (const b of f?.breadcrumb ?? (node ? [{ id: node, label: labelOfId(node) }] : [])) {
    trail.push({ id: b.id, label: b.label, value_minor: b.value_minor ?? f?.nodes.find((n) => n.id === b.id)?.value_minor ?? 0 })
  }
  const payeeNode = payee && node && f ? f.nodes.find((n) => n.id === payeeNodeId(node, payee)) : undefined
  if (payee) trail.push({ id: 'payee', label: payeeNode?.label ?? payee, value_minor: payeeNode?.value_minor ?? d?.total_minor ?? 0 })
  const selectTrail = (id: string) => (id === '' ? go({ node: null, payee: null }) : id === node ? go({ node, payee: null }) : go({ node: id, payee: null }))

  const [hover, setHover] = useState<string | null>(null)
  const [table, setTable] = useTableView('flow')
  const reloadAll = () => {
    report.reload()
    focus.reload()
    detail.reload()
  }

  // What the list beside the chart shows at each level.
  const root = f?.node
  const children: FlowNode[] = !f
    ? []
    : level === 'group'
      ? f.nodes.filter((n) => n.column === 2)
      : level === 'source'
        ? f.nodes.filter((n) => n.column === 1)
        : f.nodes.filter((n) => n.column === 3)
  const counts = payeeCounts(d)
  const label = root?.label ?? (node ? labelOfId(node) : 'All money')
  const announce = `${payee ? (payeeNode?.label ?? payee) : label}, ${formatWhole(trail[trail.length - 1].value_minor, c)}`
  const highlight = hover ?? (payee && node ? payeeNodeId(node, payee) : null)
  const transactionsHref = d && root ? `/transactions?${new URLSearchParams({ category: root.label, month: monthOf(d.end) })}` : '/transactions'

  const header = (
    <PageHeader
      title={wide || level === 'all' ? 'Money flow' : payee ? (payeeNode?.label ?? payee) : label}
      sentence={wide && words ? `Where ${words.possessive} money came from and where it went. Transfers between your own accounts are left out.` : undefined}
      person
      actions={
        r && (
          <PeriodBar
            label={periodLabel}
            onPrevious={() => shift(-1)}
            onNext={() => shift(1)}
            canNext={canNext}
            mode={wide ? mode : undefined}
            onMode={(m) => set({ period: m === 'year' ? 'year' : null })}
          />
        )
      }
    />
  )

  if (report.error && !r) {
    return (
      <>
        {header}
        <Card title="Money flow">
          <ErrorState onRetry={report.reload} />
        </Card>
      </>
    )
  }
  if (r && r.total_in_minor === 0) {
    return (
      <>
        {header}
        <Card>
          <EmptyState action={{ label: 'Add a statement', href: '/inbox?step=1' }} link={RouterLink}>
            No money in or out recorded for {words?.name}.
          </EmptyState>
        </Card>
      </>
    )
  }

  const noteLine = noteText && (
    <p role="status" className="mb-3 rounded-control bg-surface-2 px-3 py-2 text-sm text-ink">
      {noteText}
    </p>
  )

  if (!wide) {
    return (
      <>
        {header}
        {noteLine}
        <CompactFlow
          level={level}
          report={r}
          focus={f}
          detail={d}
          trail={trail}
          onTrail={selectTrail}
          onSelect={follow}
          currency={c}
          usualWords={words?.usual ?? 'a usual month'}
          categories={categories.data?.categories ?? []}
          transactionsHref={transactionsHref}
          onChanged={reloadAll}
          payeeLabel={payeeNode?.label ?? payee ?? ''}
          describe={(t) => describeTarget(t, { nodes: shown?.nodes ?? [], links: shown?.links ?? [], allMinor: all, currency: c, when: r ?? { months: 1, end: '' } }, true)}
        />
      </>
    )
  }

  const chart = (
    <Card className="min-w-0">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Trail items={trail} currency={c} onSelect={selectTrail} />
      </div>
      <h2 className="sr-only">{label}</h2>
      <p aria-live="polite" className="sr-only">
        {graph ? announce : ''}
      </p>
      {noteLine}
      {(focus.error && focus.status !== 404 && !f) || (detail.error && detail.status !== 404 && !d && level === 'payee') ? (
        <ErrorState onRetry={reloadAll} />
      ) : !shown ? (
        <Skeleton className="h-[440px]" />
      ) : table ? (
        <DataTable
          caption={`${label}: from, to, amount and share`}
          columns={['From', 'To', 'Amount', 'Share of from']}
          rows={tableRows(shown).map((row) => [row.from.label, row.to.label, formatMinor(row.value, c), `${shareOf(row.value, row.from.value_minor)}%`])}
        />
      ) : (
        <FlowSankey
          nodes={shown.nodes}
          links={shown.links}
          label={`${label}: ${formatWhole(trail[trail.length - 1].value_minor, c)}. ${HINT}`}
          rightRoom={level === 'all' ? 190 : level === 'group' ? 250 : 240}
          faded={loading || report.loading || focus.loading}
          highlight={highlight}
          onHover={setHover}
          onSelect={follow}
          onEscape={level === 'all' ? undefined : up}
          focusKey={`${node ?? ''}|${payee ?? ''}`}
          valueText={(n) => (level === 'all' && n.column === 1 ? `${formatWhole(n.value_minor, c)}, ${shareOf(n.value_minor, r?.total_in_minor ?? 0)}%` : formatWhole(n.value_minor, c))}
          sideText={(n) => {
            if (level !== 'group' || n.column !== 2) return null
            const u = vsUsual(n, c, words?.usual ?? '')
            return u && u.tone !== 'muted' ? { text: u.short, tone: u.tone } : null
          }}
          describe={(t) => describeTarget(t, { nodes: shown.nodes, links: shown.links, allMinor: all, currency: c, when: r ?? { months: 1, end: '' } }, true)}
        />
      )}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-[13px] text-muted">{HINT}</p>
        <TableToggle on={table} onChange={setTable} />
      </div>
    </Card>
  )

  const side =
    f && root && (level === 'group' || level === 'category' || level === 'source') ? (
      <LevelList
        title={level === 'group' ? `Inside ${root.label.toLowerCase()}` : level === 'source' ? `Where ${root.label} went` : 'Who was paid'}
        subtitle={
          level === 'group'
            ? `${children.length} ${children.length === 1 ? 'category' : 'categories'}${d ? `, ${d.count} payments` : ''}`
            : level === 'category'
              ? `${children.length} ${children.length === 1 ? 'payee' : 'payees'}${d ? `, ${d.count} payments` : ''}`
              : 'by group'
        }
        rows={children.map((n) => ({ node: n, count: level === 'category' ? counts.get(n.label) : undefined }))}
        parentValue={root.value_minor}
        currency={c}
        usualWords={words?.usual ?? ''}
        highlight={hover}
        onHover={setHover}
        onSelect={(n) => follow(n.id)}
        footer={level === 'group' ? 'Select a category, here or in the chart, to see who was paid.' : level === 'category' ? 'Select a payee to see the payments.' : undefined}
      />
    ) : null

  return (
    <>
      {header}
      {/* One layout for every level, so the chart is never remounted and keeps keyboard focus. */}
      <div className="grid grid-cols-12 gap-4 large:gap-5 spanning:grid-cols-2">
        <div className={side ? 'col-span-12 large:col-span-8 spanning:order-2 spanning:col-span-1' : 'col-span-12 spanning:col-span-2'}>{chart}</div>
        {side && <div className="col-span-12 large:col-span-4 spanning:order-1 spanning:col-span-1">{side}</div>}
      </div>
      {level === 'payee' && d && root && (
        <div className="mt-4">
          <PaymentsList
            title={`Payments to ${payeeNode?.label ?? payee}`}
            detail={d}
            categories={categories.data?.categories ?? []}
            currency={c}
            transactionsHref={transactionsHref}
            onChanged={reloadAll}
          />
        </div>
      )}
    </>
  )
}

