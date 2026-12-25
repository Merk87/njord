import { Navigate } from 'react-router'
import { useAuth } from '../auth'
import { PageHeader } from '../components/shell/PageHeader'
import { RouterLink } from '../components/shell/RouterLink'
import { Card, MoneyRow, ROW, RowTable } from '../components/ui'
import { isDemo } from '../demo/mode'
import { useHousehold } from '../lib/household'
import { isWide, useSizeClass } from '../lib/useUrlState'

const ROWS = [
  { href: '/flow', title: 'Money flow', secondary: 'Where the money came from and went' },
  { href: '/markets', title: 'Markets', secondary: 'Shares, RSUs and cash in other currencies' },
  { href: '/cash-plan', title: 'Cash plan', secondary: 'Will the current accounts cover what is coming' },
  { href: '/plan', title: 'Plan', secondary: 'Forecast, goals and scheduled money' },
  { href: '/settings', title: 'Settings', secondary: 'People, appearance, rates, your data' },
]

// Compact screens only: the destinations that do not fit in the tab bar.
export default function More() {
  const { signOut } = useAuth()
  const { meta } = useHousehold()
  if (isWide(useSizeClass())) return <Navigate to="/" replace />
  return (
    <>
      <PageHeader title="More" />
      <Card>
        <RowTable columns="grid-cols-[minmax(0,1fr)_1rem]" className="divide-y divide-line">
          {ROWS.map((r) => (
            <li key={r.href} className={ROW}>
              <MoneyRow href={r.href} title={r.title} secondary={r.secondary} chevron link={RouterLink} />
            </li>
          ))}
          {!isDemo() && (
            <li className={ROW}>
              <MoneyRow onClick={() => void signOut()} title="Sign out" />
            </li>
          )}
        </RowTable>
      </Card>
      <p className="mt-4 text-center text-small text-muted">
        Njord{meta?.version ? ` ${meta.version}` : ''}. Local only, nothing leaves this computer.
      </p>
    </>
  )
}
