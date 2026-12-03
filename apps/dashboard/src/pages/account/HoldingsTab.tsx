import { useState } from 'react'
import { api, errorText } from '../../api/client'
import AddShares from '../../components/markets/AddShares'
import HoldingCard from '../../components/markets/HoldingCard'
import { Button, Card, EmptyState, ErrorState, ErrorText, Modal, Skeleton } from '../../components/ui'
import { dayMonthLong } from '../../lib/dates'
import { formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { useHousehold } from '../../lib/household'
import type { Account, AccountRow, MarketsData } from '../../types'
import { BalanceLine } from './BalanceLine'


// Holdings (the old Markets page for one account): what it holds, adding shares, refreshing
// prices, and its value over a year.
export function HoldingsTab({ account, row, onChanged }: { account: Account; row: AccountRow | null; onChanged: () => void }) {
  const data = useApi<MarketsData>('/markets')
  const { currency } = useHousehold()
  const [adding, setAdding] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [problems, setProblems] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const d = data.data && Array.isArray(data.data.holdings) ? data.data : null
  const holdings = d?.holdings.filter((h) => h.account_id === account.id) ?? []
  // What this account holds, added up by the server (the browser never adds money).
  const held = d?.summary.owned_by_account?.find((a) => a.account_id === account.id) ?? null

  async function refresh() {
    setBusy(true)
    setNote(null)
    setProblems([])
    setError(null)
    try {
      const r = await api.post<{ rates: number; prices: number; errors: string[] }>('/markets/refresh')
      setNote(`Fetched ${r.rates} exchange rates and ${r.prices} prices.`)
      setProblems(r.errors ?? [])
      data.reload()
      onChanged()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  async function removeLot(id: number) {
    setError(null)
    try {
      await api.delete(`/markets/positions/${id}`)
      data.reload()
      void refresh()
    } catch (e) {
      setError(errorText(e))
    }
  }

  return (
    <div className="grid grid-cols-12 gap-4">
      <div className="col-span-12 space-y-4 large:col-span-8">
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={() => setAdding(true)}>Add shares</Button>
          <Button variant="ghost" disabled={busy} onClick={() => void refresh()}>
            Refresh prices
          </Button>
          {d?.as_of && <span className="text-small text-muted">Prices from {dayMonthLong(d.as_of)}{d.as_of.length > 10 ? `, ${d.as_of.slice(11, 16)}` : ''}</span>}
        </div>
        {note && (
          <p role="status" className="text-sm text-ink">
            {note}
          </p>
        )}
        {problems.length > 0 && (
          <div role="alert" className="rounded-control bg-warn/10 p-3 text-sm text-warn">
            {problems.map((x) => (
              <p key={x}>{x}</p>
            ))}
          </div>
        )}
        {(error || (data.error && !d)) && (error ? <ErrorText>{error}</ErrorText> : <ErrorState onRetry={data.reload} />)}
        {!d && !data.error && <Skeleton className="h-64" />}
        {d && holdings.length === 0 && (
          <Card>
            <EmptyState action={{ label: 'Add shares', onClick: () => setAdding(true) }}>Nothing held here yet. Add the shares and Njord follows their price and value.</EmptyState>
          </Card>
        )}
        {holdings.map((h) => (
          <HoldingCard key={`${h.ticker}-${h.kind}`} h={h} reporting={d?.reporting_currency ?? currency} onDelete={(id) => void removeLot(id)} />
        ))}
      </div>
      <div className="col-span-12 space-y-4 large:col-span-4">
        {holdings.length > 0 && (
          <Card title="Held here">
            <p className="figure text-title text-ink">{formatWhole(held?.owned_reporting_minor ?? 0, d?.reporting_currency ?? currency)}</p>
            {held && !held.complete && <p className="text-small text-warn">Some shares have no exchange rate yet and are not counted.</p>}
            <p className="text-small text-muted">Vested shares at today’s price; shares still to vest are not counted.</p>
          </Card>
        )}
        {row && <BalanceLine row={row} buffer={null} title="Value" />}
        {account.type.endsWith('isa') && <p className="px-1 text-small text-muted">ISA allowance: Njord does not track contributions yet, so it cannot say how much of this tax year’s allowance is used.</p>}
      </div>
      {adding && (
        <Modal title="Add shares" wide onClose={() => setAdding(false)}>
          <AddShares
            places={[account]}
            onClose={() => setAdding(false)}
            onAdded={() => {
              setAdding(false)
              data.reload()
              void refresh()
            }}
          />
        </Modal>
      )}
    </div>
  )
}
