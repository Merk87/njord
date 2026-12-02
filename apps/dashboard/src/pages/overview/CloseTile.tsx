import clsx from 'clsx'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, ErrorState, RingProgress, SkeletonRows } from '../../components/ui'
import { monthName } from '../../lib/dates'
import type { CloseStatus } from '../../lib/household'
import { useCloseStatus } from '../../lib/household'

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

// The to-dos of a month close, in the words the Inbox uses.
export function closeToDos(s: CloseStatus): string[] {
  const missing = s.accounts.filter((a) => a.needs_statement && !a.has_statement)
  const statements = missing.length === 1 ? [`Add the ${missing[0].name} statement`] : missing.length > 1 ? [`Add ${missing.length} statements`] : []
  return [
    ...statements,
    ...(s.balances_missing > 0 ? [`Type ${plural(s.balances_missing, 'balance', 'balances')}`] : []),
    ...(s.payees_need_category > 0 ? [`Name ${plural(s.payees_need_category, 'payee', 'payees')}`] : []),
  ]
}

// "Add the Sam Current statement and type 2 balances."
export function sentenceOf(items: string[]): string {
  const parts = items.map((t, i) => (i === 0 ? t : t[0].toLowerCase() + t.slice(1)))
  const joined = parts.length <= 1 ? parts.join('') : `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`
  return `${joined}.`
}

export const closeLabel = (s: CloseStatus) => `Close ${monthName(`${s.month}-01`)}`

// "Is the month closed?": a ring of accounts up to date and what is left.
export function CloseTile({ compact }: { compact?: boolean }) {
  const res = useCloseStatus()
  const s = res.data
  const todos = s ? closeToDos(s) : []
  const month = s ? monthName(`${s.month}-01`) : ''
  return (
    <Card
      title={s ? (s.closed ? `${month} is closed` : closeLabel(s)) : 'Close the month'}
      subtitle={s && !compact ? `${s.done} of ${s.total} accounts are up to date` : undefined}
      className="h-full"
    >
      <div aria-busy={res.loading && !s}>
        {res.error && !s && <ErrorState onRetry={res.reload} />}
        {!s && !res.error && <SkeletonRows rows={3} />}
        {s && (
          <>
            <div className="flex items-center gap-4">
              {compact ? (
                <p className="text-sm text-ink">
                  <span className="figure mr-2 text-title">
                    {s.done}/{s.total}
                  </span>{' '}
                  accounts up to date.{todos.length > 0 && ` ${sentenceOf(todos)}`}
                </p>
              ) : (
                <>
                  <RingProgress done={s.done} total={s.total} label="accounts up to date" />
                  {todos.length > 0 ? (
                    <ul className="space-y-1 text-sm text-ink">
                      {todos.map((t) => (
                        <li key={t}>{t}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-sm text-muted">{s.closed ? 'Everything for the month is in.' : 'Everything is in. Close it when you are ready.'}</p>
                  )}
                </>
              )}
            </div>
            <RouterLink
              href={s.closed ? `/inbox?month=${s.month}&step=4` : '/inbox'}
              className={clsx(
                'mt-4 flex min-h-11 w-full items-center justify-center rounded-control px-3.5 py-2 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent',
                compact ? 'bg-accent text-page hover:opacity-90' : 'border border-line bg-surface text-ink hover:bg-surface-2',
              )}
            >
              {s.closed ? `See ${month}` : 'Carry on'}
            </RouterLink>
          </>
        )}
      </div>
    </Card>
  )
}
