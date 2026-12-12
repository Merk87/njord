import clsx from 'clsx'
import { RouterLink } from '../../components/shell/RouterLink'
import { Card, MoneyRow, OwnerDots, ROW, RowTable } from '../../components/ui'
import { formatWhole } from '../../lib/money'
import type { Account, AccountRow, Member } from '../../types'

// What owed accounts count as: shown negative in lists.
export const signedBalance = (r: AccountRow) => (r.gbp_balance === null ? null : r.kind === 'liability' ? -r.gbp_balance : r.gbp_balance)

// The five largest balances, assets or owed, each a link to its account.
export function BiggestAccountsTile({ rows, accounts, members, currency }: { rows: AccountRow[]; accounts: Account[]; members: Member[]; currency: string }) {
  const owners = new Map(accounts.map((a) => [a.id, a.owners]))
  const top = rows
    .filter((r) => r.gbp_balance !== null)
    .sort((a, b) => Math.abs(b.gbp_balance ?? 0) - Math.abs(a.gbp_balance ?? 0))
    .slice(0, 5)
  return (
    <Card
      title="Biggest accounts"
      action={
        <RouterLink href="/accounts" className="text-sm font-semibold text-accent hover:underline">
          All {rows.length} accounts
        </RouterLink>
      }
      className="h-full"
    >
      <RowTable columns="grid-cols-[2.25rem_minmax(0,1fr)_auto]" className="divide-y divide-line">
        {top.map((r) => {
          // A debt going down is the household getting better off: show it the way the balance moves.
          const change = r.change_minor === null || r.change_minor === undefined ? r.change_minor : r.kind === 'liability' ? -r.change_minor : r.change_minor
          return (
            <li key={r.account_id} className={ROW}>
              <MoneyRow
                href={`/accounts/${r.account_id}`}
                link={RouterLink}
                marker={<OwnerDots owners={owners.get(r.account_id) ?? []} members={members} bar={false} />}
                title={r.name}
                amount={formatWhole(signedBalance(r) ?? 0, currency)}
                after={
                  <>
                    {/* Converted into the general currency: the amount the account actually holds, small. */}
                    {r.currency !== currency && r.native_balance !== null && (
                      <span data-native className="figure block text-label text-muted">
                        {formatWhole(r.kind === 'liability' ? -r.native_balance : r.native_balance, r.currency)}
                      </span>
                    )}
                    {change !== null && change !== undefined && (
                      <span className={clsx('figure', change > 0 ? 'text-ok' : change < 0 ? 'text-danger' : 'text-muted')}>{formatWhole(change, currency, { sign: true })}</span>
                    )}
                  </>
                }
              />
            </li>
          )
        })}
      </RowTable>
    </Card>
  )
}
