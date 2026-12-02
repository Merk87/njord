import { useLocation, useNavigate } from 'react-router-dom'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { SegmentedControl } from '../../components/ui'
import { SpendingView } from './SpendingView'
import { TransactionsView } from './TransactionsView'

// Transactions and Spending behind one control: /transactions and /transactions/spending.
export default function TransactionsPage() {
  const { pathname, search } = useLocation()
  const navigate = useNavigate()
  const spending = pathname.startsWith('/transactions/spending')
  const keepView = new URLSearchParams(search).get('view')
  const to = (path: string) => `${path}${keepView ? `?view=${encodeURIComponent(keepView)}` : ''}`
  return (
    <>
      <PageHeader
        title={spending ? 'Spending' : 'Transactions'}
        person
        actions={
          <>
            <SegmentedControl
              label="Show"
              options={[
                { value: 'transactions', label: 'Transactions' },
                { value: 'spending', label: 'Spending' },
              ]}
              value={spending ? 'spending' : 'transactions'}
              onChange={(v) => navigate(to(v === 'spending' ? '/transactions/spending' : '/transactions'))}
            />
            <RouterLink href="/inbox?step=1" className="rounded-control border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
              Add a file
            </RouterLink>
          </>
        }
      />
      {spending ? <SpendingView /> : <TransactionsView />}
    </>
  )
}
