import { useState, type ReactNode } from 'react'
import { api, errorText } from '../../api/client'
import AddShares from '../../components/markets/AddShares'
import ForeignCard from '../../components/markets/ForeignCard'
import HoldingCard from '../../components/markets/HoldingCard'
import { PageHeader } from '../../components/shell/PageHeader'
import { RouterLink } from '../../components/shell/RouterLink'
import { Button, Card, EmptyState, ErrorState, ErrorText, Modal, Skeleton } from '../../components/ui'
import { dayMonthLong } from '../../lib/dates'
import { formatWhole } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { useHousehold } from '../../lib/household'
import type { Account, MarketsData } from '../../types'

// Accounts that can hold shares, as before the redesign: the first shares of a pension or an
// "other asset" are added here, and the account then gets its own Holdings tab.
export const HOLDS_SHARES_ANYWHERE = ['investment', 'stocks_isa', 'other_asset', 'pension']

function Figure({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="rounded-tile-compact bg-surface p-tile-compact shadow-tile medium:rounded-tile medium:px-6 medium:py-5">
      <p className="text-sm text-muted">{label}</p>
      <p className="figure mt-1 text-title text-ink">{value}</p>
      <p className="mt-0.5 text-small text-muted">{hint}</p>
    </div>
  )
}

function Section({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  const id = `markets-${title.toLowerCase().replace(/[^a-z]+/g, '-')}` // one IDREF, no spaces
  return (
    <section aria-labelledby={id} className="space-y-3">
      <div>
        <h2 id={id} className="text-heading font-semibold text-ink">
          {title}
        </h2>
        <p className="text-small text-muted">{hint}</p>
      </div>
      {children}
    </section>
  )
}

// Every share the household holds, in every account, with what is still to vest and the cash held
// in other currencies (the old Markets page, back as its own section). Each account's Holdings tab
// shows the same cards for that account alone.
export default function MarketsPage() {
  const data = useApi<MarketsData>('/markets')
  const { currency } = useHousehold()
  const accounts = useApi<Account[]>('/accounts')
  const [adding, setAdding] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [problems, setProblems] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const d = data.data && Array.isArray(data.data.holdings) ? data.data : null
  const places = (Array.isArray(accounts.data) ? accounts.data : []).filter((a) => a.status === 'active' && a.kind === 'asset' && HOLDS_SHARES_ANYWHERE.includes(a.type))
  const open = d?.holdings.filter((h) => h.kind === 'open_market') ?? []
  const rsus = d?.holdings.filter((h) => h.kind === 'rsu') ?? []
  const s = d?.summary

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
    <>
      <PageHeader
        title="Markets"
        sentence="The shares you hold, what is still to vest, and the cash you keep in other currencies, valued at the latest prices."
        actions={
          <>
            <Button variant="ghost" disabled={busy} onClick={() => void refresh()}>
              Refresh prices
            </Button>
            <Button onClick={() => setAdding(true)}>Add shares</Button>
          </>
        }
      />
      <div className="space-y-6">
        {d?.as_of && <p className="-mt-3 text-small text-muted">Prices from {dayMonthLong(d.as_of)}{d.as_of.length > 10 ? `, ${d.as_of.slice(11, 16)}` : ''}</p>}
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
        {error && <ErrorText>{error}</ErrorText>}
        {data.error && !d && <ErrorState onRetry={data.reload} />}
        {!d && !data.error && <Skeleton className="h-64" />}

        {s && d && (d.holdings.length > 0 || d.foreign.length > 0) && (
          <section aria-label="Summary">
            <div className="grid gap-3 medium:grid-cols-3">
              <Figure label="Shares you own" value={formatWhole(s.owned_reporting_minor, d.reporting_currency)} hint="Counted in net worth" />
              <Figure label="Still to vest" value={formatWhole(s.unvested_reporting_minor, d.reporting_currency)} hint="RSUs not yet yours: not in net worth" />
              <Figure label="Cash in other currencies" value={formatWhole(s.foreign_reporting_minor, d.reporting_currency)} hint="Converted at today’s rate" />
            </div>
            {!s.complete && <p className="mt-2 text-small text-warn">Some figures are left out because an exchange rate is missing.</p>}
          </section>
        )}

        {d && d.holdings.length === 0 && (
          <Card>
            <EmptyState action={{ label: 'Add shares', onClick: () => setAdding(true) }}>
              Add the shares you hold and Njord follows their price and value. Open market purchases, RSU vests, shares still to vest and whole vesting schedules all go in from the same form. The account comes first: an investment, stocks and shares ISA, pension or other asset account, in the currency it is counted in.
            </EmptyState>
          </Card>
        )}

        {rsus.length > 0 && (
          <Section title="RSUs" hint="Granted by an employer. Only vested shares are yours and count in net worth; later vests wait in the schedule.">
            <div className="grid gap-4 large:grid-cols-2">
              {rsus.map((h) => (
                <HoldingCard key={`${h.account_id}-${h.ticker}-${h.kind}`} h={h} reporting={d?.reporting_currency ?? currency} onDelete={(id) => void removeLot(id)} />
              ))}
            </div>
          </Section>
        )}
        {open.length > 0 && (
          <Section title="Open market" hint="Shares you bought.">
            <div className="grid gap-4 large:grid-cols-2">
              {open.map((h) => (
                <HoldingCard key={`${h.account_id}-${h.ticker}-${h.kind}`} h={h} reporting={d?.reporting_currency ?? currency} onDelete={(id) => void removeLot(id)} />
              ))}
            </div>
          </Section>
        )}
        {d && d.foreign.length > 0 && (
          <Section title="Cash in other currencies" hint="Balances in other currencies, with what the exchange rate did to them.">
            <div className="grid gap-4 large:grid-cols-2">
              {d.foreign.map((f) => (
                <ForeignCard key={f.account_id} f={f} reporting={d.reporting_currency} />
              ))}
            </div>
          </Section>
        )}
        {d && d.holdings.length > 0 && (
          <p className="text-small text-muted">
            Each account also has these cards on its own Holdings tab, in{' '}
            <RouterLink href="/accounts" className="font-semibold text-accent hover:underline">
              Accounts
            </RouterLink>
            .
          </p>
        )}
      </div>
      {adding && (
        <Modal title="Add shares" wide onClose={() => setAdding(false)}>
          <AddShares
            places={places}
            onClose={() => setAdding(false)}
            onAdded={() => {
              setAdding(false)
              data.reload()
              void refresh()
            }}
          />
        </Modal>
      )}
    </>
  )
}
