import { useState, type FormEvent } from 'react'
import { api, ApiError } from '../../api/client'
import ForeignCard from '../../components/markets/ForeignCard'
import { Badge, Button, Card, ConfirmDelete, EmptyState, ErrorState, ErrorText, Input, Label, SkeletonRows } from '../../components/ui'
import { isValidAmount } from '../../lib/amount'
import { now } from '../../lib/clock'
import { isoDate, longDate } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { useQueryState } from '../../lib/useUrlState'
import type { Account, MarketsData, Snapshot } from '../../types'

const SOURCE: Record<string, string> = { manual: 'typed', import: 'import', statement: 'statement', estimate: 'estimate', market: 'market value', csv: 'import', seed: 'demo data' }
export const sourceWord = (s: string) => SOURCE[s] ?? s

// Balances (moved from the old Balances page, for one account): every record with where it came
// from, adding one, and deleting one with a second click.
export function BalancesTab({ account, onChanged }: { account: Account; onChanged: () => void }) {
  const history = useApi<Snapshot[]>(`/snapshots?account_id=${account.id}`)
  const markets = useApi<MarketsData>(account.currency !== 'GBP' ? '/markets' : null)
  const { get, set } = useQueryState()
  const [date, setDate] = useState(() => isoDate(now()))
  const [amount, setAmount] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const list = Array.isArray(history.data) ? history.data : null
  const foreign = markets.data?.foreign?.find((f) => f.account_id === account.id)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setSaved(false)
    if (!isValidAmount(amount, account.currency)) {
      setError(`Enter a valid amount for ${account.currency} (at most ${account.currency === 'JPY' ? 0 : account.currency === 'KWD' ? 3 : 2} decimal places)`)
      return
    }
    setError(null)
    try {
      await api.post('/snapshots', { account_id: account.id, as_of: date, amount })
      setAmount('')
      setSaved(true)
      history.reload()
      onChanged()
      if (get('record')) set({ record: null }, 'replace')
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not reach the server')
    }
  }

  async function remove(id: number) {
    setError(null)
    setSaved(false)
    try {
      await api.delete(`/snapshots/${id}`)
      history.reload()
      onChanged()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not reach the server')
    }
  }

  return (
    <div className="grid grid-cols-12 gap-4">
      <div className="col-span-12 large:col-span-8">
        <Card title="Balance records">
          <div aria-busy={history.loading && !list}>
            {history.error && !list && <ErrorState onRetry={history.reload} />}
            {!list && !history.error && <SkeletonRows rows={6} />}
            {list && list.length === 0 && <EmptyState>No balances recorded yet. Record the first one here or close a month in the Inbox.</EmptyState>}
            {list && list.length > 0 && (
              <ul className="divide-y divide-line">
                {list.map((s) => (
                  <li key={s.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                    <span className="w-28 text-ink">{longDate(s.as_of)}</span>
                    <Badge>{sourceWord(s.source)}</Badge>
                    <span className="figure ml-auto text-ink">{formatMinor(account.kind === 'liability' ? -s.amount_minor : s.amount_minor, s.currency)}</span>
                    <ConfirmDelete label={`Delete the balance of ${longDate(s.as_of)}`} onConfirm={() => void remove(s.id)} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>
      </div>
      <div className="col-span-12 space-y-4 large:col-span-4">
        <Card title="Record a balance">
          <form onSubmit={submit} className="space-y-3">
            <Label text="Date">
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
            </Label>
            <Label text={`Balance (${account.currency})${account.kind === 'liability' ? ', what you owe' : ''}`}>
              <Input kind="money" currency={account.currency} negative autoFocus={get('record') === '1'} value={amount} onChange={(e) => setAmount(e.target.value)} />
            </Label>
            {error && <ErrorText>{error}</ErrorText>}
            {saved && (
              <p role="status" className="text-sm text-ok">
                Saved.
              </p>
            )}
            <Button type="submit" disabled={!amount.trim()}>
              Save balance
            </Button>
          </form>
        </Card>
        {foreign && <ForeignCard f={foreign} />}
      </div>
    </div>
  )
}
