import { useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { ImportsList } from '../../components/imports/ImportsList'
import { PageHeader } from '../../components/shell/PageHeader'
import { Card, EmptyState, ErrorState, OwnerDots, Skeleton, Tabs, type TabSpec } from '../../components/ui'
import { RouterLink } from '../../components/shell/RouterLink'
import { now } from '../../lib/clock'
import { dayMonthLong, isoDate, monthsBefore } from '../../lib/dates'
import { useHousehold } from '../../lib/household'
import { typeLabel } from '../../lib/labels'
import { formatMinor, formatWhole } from '../../lib/money'
import { bpToPercent } from '../../lib/shares'
import { useApi } from '../../lib/useApi'
import { isWide, useSizeClass, useUrlState } from '../../lib/useUrlState'
import type { Account, MarketsData, Overview, Snapshot } from '../../types'
import { ActivityTab } from './ActivityTab'
import { BalancesTab, sourceWord } from './BalancesTab'
import { DetailsTab } from './DetailsTab'
import { HoldingsTab } from './HoldingsTab'
import { RepaymentTab } from './RepaymentTab'

export type AccountTab = 'activity' | 'repayment' | 'holdings' | 'balances' | 'details'
export const ALL: readonly AccountTab[] = ['activity', 'repayment', 'holdings', 'balances', 'details']
const LABEL: Record<AccountTab, string> = { activity: 'Activity', repayment: 'Repayment', holdings: 'Holdings', balances: 'Balances', details: 'Details' }
const ACTIVITY = ['current', 'savings', 'cash_isa', 'credit_card']
export const HOLDS_SHARES = ['investment', 'stocks_isa']

// Which sections an account has depends on its type; the first is the default.
export function tabsFor(type: string, holdsShares: boolean): AccountTab[] {
  if (type === 'mortgage') return ['repayment', 'balances', 'details']
  if (HOLDS_SHARES.includes(type) || holdsShares) return ['holdings', 'balances', 'details']
  if (ACTIVITY.includes(type)) return ['activity', 'balances', 'details']
  return ['balances', 'details']
}

// "Northbank current account, Alex and Sam 50/50"
function describe(a: Account) {
  const owners = a.owners.map((o) => o.member_name)
  const who = owners.length > 1 ? `${owners.slice(0, -1).join(', ')} and ${owners[owners.length - 1]} ${a.owners.map((o) => bpToPercent(o.share_bp)).join('/')}` : owners[0] ?? ''
  return `${a.institution} ${typeLabel(a.type).toLowerCase().replace(/s$/, '')}${who ? `, ${who}` : ''}`
}

export default function AccountDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const wide = isWide(useSizeClass())
  const { members } = useHousehold()
  const accounts = useApi<Account[]>('/accounts')
  const today = useMemo(() => isoDate(now()), [])
  const start = useMemo(() => isoDate(monthsBefore(now(), 12)), [])
  const overview = useApi<Overview>(`/reports/overview?start=${start}&end=${today}`)
  const snapshots = useApi<Snapshot[]>(id ? `/snapshots?account_id=${encodeURIComponent(id)}` : null)
  const markets = useApi<MarketsData>('/markets')
  const account = Array.isArray(accounts.data) ? accounts.data.find((a) => String(a.id) === id) : undefined
  const row = overview.data?.accounts?.find((r) => String(r.account_id) === id) ?? null
  const holdsShares = !!markets.data?.holdings?.some((h) => String(h.account_id) === id)
  const tabs = account ? tabsFor(account.type, holdsShares) : []
  const [asked, setTab] = useUrlState<AccountTab>('tab', tabs[0] ?? 'balances', { values: ALL })
  const tab = tabs.includes(asked) ? asked : tabs[0]
  const [stamp, setStamp] = useState(0) // bumped after an undo, so the open tab reads the account again
  const reload = () => {
    accounts.reload()
    overview.reload()
    snapshots.reload()
  }

  if (accounts.error && !accounts.data) {
    return (
      <>
        <PageHeader title="Account" back={{ label: 'Accounts', href: '/accounts' }} />
        <ErrorState onRetry={accounts.reload} />
      </>
    )
  }
  if (!account) {
    return (
      <>
        <PageHeader title="Account" back={{ label: 'Accounts', href: '/accounts' }} />
        {accounts.data ? (
          <Card>
            <EmptyState action={{ label: 'All accounts', href: '/accounts' }} link={RouterLink}>
              There is no such account. It may have been deleted.
            </EmptyState>
          </Card>
        ) : (
          <Skeleton className="h-64" />
        )}
      </>
    )
  }

  const last = Array.isArray(snapshots.data) ? snapshots.data[0] : undefined
  const owed = account.kind === 'liability'
  const native = row?.native_balance ?? last?.amount_minor ?? null
  const balance = native === null ? null : owed ? -native : native
  const tabSpecs: TabSpec<AccountTab>[] = tabs.map((t) => ({ id: t, label: LABEL[t] }))

  return (
    <>
      <PageHeader
        title={
          <span className="inline-flex items-center gap-2">
            {account.name}
            <span aria-hidden="true">
              <OwnerDots owners={account.owners} members={members} bar={false} />
            </span>
          </span>
        }
        back={{ label: 'Accounts', href: '/accounts' }}
        sentence={describe(account)}
        actions={
          balance !== null && (
            <div className="text-right">
              <p className={`figure-display text-[2.5rem] ${owed ? 'text-danger' : 'text-ink'}`}>{owed ? formatWhole(balance, account.currency) : formatMinor(balance, account.currency)}</p>
              {last && (
                <p className="text-small text-muted">
                  {owed ? 'owed on ' : ''}
                  {dayMonthLong(last.as_of)}, {sourceWord(last.source)}
                </p>
              )}
            </div>
          )
        }
      />
      {account.status === 'closed' && <p className="mb-3 text-sm text-muted">This account is closed{account.closed_on ? ` since ${dayMonthLong(account.closed_on)}` : ''}; its history stays here.</p>}
      <Tabs key={stamp} label={`${account.name} sections`} tabs={tabSpecs} value={tab} onChange={setTab}>
        {(t) =>
          t === 'activity' ? (
            <ActivityTab account={account} row={row} wide={wide} />
          ) : t === 'repayment' ? (
            <RepaymentTab account={account} onChanged={reload} />
          ) : t === 'holdings' ? (
            <HoldingsTab account={account} row={row} onChanged={reload} />
          ) : t === 'balances' ? (
            <BalancesTab account={account} onChanged={reload} />
          ) : (
            <DetailsTab account={account} members={members} onChanged={reload} onDeleted={() => navigate('/accounts', { replace: true })} />
          )
        }
      </Tabs>
      <div className="mt-6">
        <ImportsList
          accountId={account.id}
          accountName={account.name}
          onChanged={() => {
            reload()
            setStamp((n) => n + 1)
          }}
        />
      </div>
    </>
  )
}
