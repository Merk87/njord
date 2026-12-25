import clsx from 'clsx'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, EmptyState, ErrorState, MoneyRow, ROW, RowTable, SkeletonRows } from '../../components/ui'
import { dayMonth, dayMonthLong } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { useHousehold } from '../../lib/household'
import type { CashPlanData, PlannerAccount } from '../../types'

// The account whose bills matter most in the next fortnight: the one the plan wants topped up,
// else the one with the most going out.
export function billsAccount(plan: CashPlanData): PlannerAccount | null {
  const target = plan.transfers[0]?.to_account_id
  const byTarget = plan.accounts.find((a) => a.account_id === target)
  if (byTarget) return byTarget
  const out = (a: PlannerAccount) => a.events.filter((e) => e.amount_minor < 0).length
  return [...plan.accounts].sort((a, b) => out(b) - out(a))[0] ?? null
}

// "What is coming?": the bills account's next 14 days, the day it would dip below its buffer, and
// the move the cash plan suggests.
export function ComingUpTile({ compact }: { compact?: boolean }) {
  const res = useApi<CashPlanData>('/planner?days=14')
  const plan = res.data && Array.isArray(res.data.accounts) ? res.data : null
  const account = plan ? billsAccount(plan) : null
  const transfer = plan && account ? plan.transfers.find((t) => t.to_account_id === account.account_id) : undefined
  const href = account ? `/cash-plan?account=${account.account_id}` : '/cash-plan'
  const events = account ? account.events.filter((e) => e.kind === 'item') : []
  const { currency } = useHousehold()
  const c = plan?.currency ?? currency // the plan is in the general currency
  return (
    <Card
      title="Coming up"
      subtitle={account ? `${account.name}, next 14 days` : undefined}
      action={
        <RouterLink href={href} className="text-sm font-semibold text-accent hover:underline">
          Cash plan
        </RouterLink>
      }
      className="h-full"
    >
      <div aria-busy={res.loading && !plan}>
        {res.error && !plan && <ErrorState onRetry={res.reload} />}
        {!plan && !res.error && <SkeletonRows rows={4} />}
        {plan && events.length === 0 && (
          <EmptyState action={{ label: 'Open the cash plan', href: '/cash-plan' }} link={RouterLink}>
            Nothing is due in the next 14 days.
          </EmptyState>
        )}
        {plan && account && events.length > 0 && (
          <RowTable columns="grid-cols-[3.5rem_minmax(0,1fr)_auto]" className="divide-y divide-line">
            {events.slice(0, compact ? 4 : 6).map((e, i) => {
              const dips = account.first_breach === e.on && account.lowest_before_minor < account.buffer_minor
              return (
                <li key={`${e.on}-${i}`} className={ROW}>
                  <MoneyRow
                    href={href}
                    link={RouterLink}
                    marker={<span className="w-14 text-small text-muted">{dayMonth(e.on)}</span>}
                    title={e.label}
                    secondary={
                      dips && !compact ? (
                        <span className="font-semibold text-danger">
                          {account.name} drops to {formatWhole(account.lowest_before_minor, c)}, below its {formatWhole(account.buffer_minor, c)} buffer
                        </span>
                      ) : undefined
                    }
                    amount={compact ? formatWhole(e.amount_minor, c, { sign: e.amount_minor > 0 }) : formatMinor(e.amount_minor, c, { sign: e.amount_minor > 0 })}
                    amountClassName={clsx(e.amount_minor > 0 && 'text-ok')}
                  />
                </li>
              )
            })}
          </RowTable>
        )}
        {plan && account && account.first_breach && compact && (
          <p className="mt-2 text-sm font-semibold text-danger">
            {account.name} drops below its buffer on {dayMonthLong(account.first_breach)}
          </p>
        )}
        {transfer && !compact && (
          <RouterLink
            href={href}
            className="mt-3 flex min-h-11 w-full items-center justify-center rounded-control bg-accent px-3.5 py-2 text-sm font-semibold text-page hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            Move {formatWhole(transfer.suggested_minor, c)} from {transfer.from_name}
          </RouterLink>
        )}
      </div>
    </Card>
  )
}
