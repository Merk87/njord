import { Navigate } from 'react-router-dom'
import { Skeleton } from '../../components/ui'
import { useApi } from '../../lib/useApi'
import type { Account } from '../../types'

// Old addresses: to the one account they meant if there is exactly one, else to
// Accounts grouped.
function ToSingle({ match, tab }: { match: (a: Account) => boolean; tab: string }) {
  const accounts = useApi<Account[]>('/accounts')
  if (!accounts.data && !accounts.error) return <Skeleton className="h-40" />
  const found = (Array.isArray(accounts.data) ? accounts.data : []).filter((a) => a.status === 'active' && match(a))
  return <Navigate replace to={found.length === 1 ? `/accounts/${found[0].id}?tab=${tab}` : '/accounts?by=group'} />
}

export const MortgagesRedirect = () => <ToSingle match={(a) => a.type === 'mortgage'} tab="repayment" />
