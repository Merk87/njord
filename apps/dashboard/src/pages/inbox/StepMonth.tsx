import clsx from 'clsx'
import { useState } from 'react'
import { api, errorText } from '../../api/client'
import { RouterLink } from '../../components/shell/RouterLink'
import { Badge, Button, Card, ErrorState, ErrorText, PersonMark, ROW, RowTable, Skeleton } from '../../components/ui'
import { addMonths, dayMonthLong, monthEnd as endOf, monthName } from '../../lib/dates'
import type { CloseStatus } from '../../lib/household'
import { typeLabel } from '../../lib/labels'
import { formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import type { Member, Overview } from '../../types'

const tone = (n: number) => (n > 0 ? 'text-ok' : n < 0 ? 'text-danger' : 'text-muted')

function PersonChange({ member, members, monthEnd, start }: { member: Member; members: Member[]; monthEnd: string; start: string }) {
  const res = useApi<Overview>(`/reports/overview?view=member:${member.id}&start=${start}&end=${monthEnd}`)
  const change = res.data?.kpis?.change_vs_previous_month
  return (
    <li className="inline-flex items-center gap-2 rounded-full bg-surface-2 py-1 pr-3 pl-1 text-sm">
      <PersonMark people={members} id={member.id} name={member.name} />
      {member.name}
      {change !== null && change !== undefined && <span className={clsx('figure', tone(change))}>{formatWhole(change, res.data!.reporting_currency, { sign: true })}</span>}
    </li>
  )
}

// Step 4: the month in one line, what moved it, and closing it.
export function StepMonth({ month, status, members, onClosed }: { month: string; status: CloseStatus | null; members: Member[]; onClosed: () => void }) {
  const monthEnd = endOf(month)
  const start = endOf(addMonths(month, -2))
  const res = useApi<Overview>(`/reports/overview?start=${start}&end=${monthEnd}`)
  const [error, setError] = useState<string | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const name = monthName(`${month}-01`)
  const before = monthName(`${addMonths(month, -1)}-01`)
  const o = res.data && res.data.kpis ? res.data : null
  const c = o?.reporting_currency ?? 'GBP'
  const change = o?.kpis.change_vs_previous_month ?? null
  // A type whose change is not known (no balance at one of the two dates) is left out.
  const moves = (o?.changes_by_type ?? [])
    .filter((m): m is typeof m & { change_minor: number } => m.change_minor !== null && m.change_minor !== 0)
    .sort((a, b) => Math.abs(b.change_minor) - Math.abs(a.change_minor))
  const biggest = moves[0]

  async function close() {
    setBusy(true)
    setError(null)
    try {
      await api.post('/close', { month })
      setSaid(`${name} closed.`)
      onClosed()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <Card title={`${name} in one line`}>
        <div aria-busy={res.loading && !o}>
          {res.error && !o && <ErrorState onRetry={res.reload} />}
          {!o && !res.error && <Skeleton className="h-16" />}
          {o && (
            <>
              <p className="text-question text-ink">
                {change === null ? (
                  <>Net worth is {formatWhole(o.kpis.net_worth, c)}.</>
                ) : (
                  <>
                    <span className={clsx('figure', tone(change))}>{formatWhole(change, c, { sign: true })}</span>.{' '}
                    {change > 0 ? 'The household is better off' : change < 0 ? 'The household is worse off' : 'The household is where it was'} than at the end of {before}. Net worth is{' '}
                    <span className="figure">{formatWhole(o.kpis.net_worth, c)}</span>.
                  </>
                )}
              </p>
              {members.length > 1 && (
                <ul className="mt-3 flex flex-wrap gap-2" aria-label="By person">
                  {members.map((m) => (
                    <PersonChange key={m.id} member={m} members={members} monthEnd={monthEnd} start={start} />
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      </Card>
      {o && moves.length > 0 && (
        <Card title="What moved it">
          <RowTable columns="grid-cols-[minmax(0,1fr)_auto]" className="divide-y divide-line">
            {moves.map((m) => (
              <li key={`${m.kind}-${m.type}`} className={clsx(ROW, 'items-center py-2 text-sm')}>
                <span className="min-w-0 text-ink">{typeLabel(m.type)}</span>
                <span className={clsx('figure text-right', m.kind === 'liability' ? tone(-m.change_minor) : tone(m.change_minor))}>{formatWhole(m.change_minor, c, { sign: true })}</span>
              </li>
            ))}
          </RowTable>
          {biggest && (
            <p className="mt-3 text-sm text-ink">
              {typeLabel(biggest.type)} {biggest.kind === 'liability' ? (biggest.change_minor > 0 ? 'grew by' : 'came down by') : biggest.change_minor > 0 ? 'rose' : 'fell'} {formatWhole(Math.abs(biggest.change_minor), c)}.{' '}
              <RouterLink href={`/flow?end=${monthEnd}`} className="font-semibold text-accent hover:underline">
                See where it went
              </RouterLink>
            </p>
          )}
        </Card>
      )}
      {error && <ErrorText>{error}</ErrorText>}
      <p aria-live="polite" className="sr-only">
        {said}
      </p>
      <div className="flex flex-wrap items-center justify-end gap-3">
        {status?.closed ? (
          <p className="text-sm text-ink">
            <Badge tone="ok">Closed</Badge>
            <span className="ml-2">{status.closed_at ? `${name} was closed on ${dayMonthLong(status.closed_at)}.` : `${name} is closed.`}</span>
          </p>
        ) : (
          <Button onClick={() => void close()} disabled={busy}>
            Close {name}
          </Button>
        )}
      </div>
    </div>
  )
}
