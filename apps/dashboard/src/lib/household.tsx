import { createContext, useContext, useMemo, type ReactNode } from 'react'
import type { Member, Meta } from '../types'
import { useApi } from './useApi'

// What every page needs about the household, fetched once by the shell: its people (in creation
// order, which is also their colour order), whether it is the demo, and the version.
// The shell also keeps the month-end status, for the Inbox count; pages that change it reload it.
interface Household {
  members: Member[]
  meta: Meta | null
  currency: string
  close: CloseStatus | null
  reloadClose: () => void
  reloadMembers: () => void
  reloadMeta: () => void
}
const HouseholdContext = createContext<Household>({ members: [], meta: null, currency: 'GBP', close: null, reloadClose: () => {}, reloadMembers: () => {}, reloadMeta: () => {} })

export function HouseholdProvider({ children }: { children: ReactNode }) {
  const members = useApi<Member[]>('/members')
  const meta = useApi<Meta>('/meta')
  const close = useApi<CloseStatus>('/close/status')
  const value = useMemo(() => {
    const list = Array.isArray(members.data) ? [...members.data].sort((a, b) => a.id - b.id) : []
    const m = meta.data && typeof meta.data === 'object' && 'reporting_currency' in meta.data ? meta.data : null
    return {
      members: list,
      meta: m,
      currency: m?.reporting_currency ?? 'GBP',
      close: isCloseStatus(close.data) ? close.data : null,
      reloadClose: close.reload,
      reloadMembers: members.reload,
      reloadMeta: meta.reload,
    }
  }, [members.data, meta.data, close.data, close.reload, members.reload, meta.reload])
  return <HouseholdContext value={value}>{children}</HouseholdContext>
}

export const useHousehold = () => useContext(HouseholdContext)

// The month-end to-dos: statements not received, balances not typed, payees without a category.
export interface CloseAccount {
  account_id: number
  name: string
  has_balance: boolean
  needs_statement: boolean
  has_statement: boolean
}
export interface CloseStatus {
  month: string
  month_end: string
  closed: boolean
  closed_at: string | null
  accounts: CloseAccount[]
  balances_missing: number
  statements_missing: number
  payees_need_category: number
  done: number
  total: number
}

export const isCloseStatus = (v: unknown): v is CloseStatus => !!v && typeof v === 'object' && 'balances_missing' in v

export const toDoCount = (s: CloseStatus | null) => (s ? s.statements_missing + s.balances_missing + s.payees_need_category : 0)

export function useCloseStatus(month?: string) {
  const res = useApi<CloseStatus>(month ? `/close/status?month=${month}` : '/close/status')
  return { ...res, data: isCloseStatus(res.data) ? res.data : null }
}
