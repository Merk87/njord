import clsx from 'clsx'
import { useState, type FormEvent } from 'react'
import { api, errorText } from '../../api/client'
import ForeignCard from '../../components/markets/ForeignCard'
import { Badge, Button, Card, ConfirmDelete, EmptyState, ErrorState, ErrorText, Input, Label, ROW, RowTable, SkeletonRows } from '../../components/ui'
import { isValidAmount } from '../../lib/amount'
import { now } from '../../lib/clock'
import { isoDate, longDate } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import { useApi } from '../../lib/useApi'
import { useQueryState } from '../../lib/useUrlState'
import { useHousehold } from '../../lib/household'
import type { Account, MarketsData, Snapshot } from '../../types'

// Date, where the balance came from, the amount, Delete. In a narrow box the source sits under the
// date. Delete is as wide as its widest row: while one row asks to confirm, the amounts all move.
const RECORD_COLUMNS = 'grid-cols-[minmax(0,1fr)_auto_auto] @md:grid-cols-[7rem_minmax(0,1fr)_auto_auto]'
const UNDER_THE_DATE = 'col-start-1 row-start-2 justify-self-start @md:col-start-auto @md:row-start-auto'

const SOURCE: Record<string, string> = { manual: 'typed', import: 'import', statement: 'statement', estimate: 'estimate', market: 'market value', csv: 'import', seed: 'demo data' }
export const sourceWord = (s: string) => SOURCE[s] ?? s

// Balances: every record with where it came
// from, adding one, and deleting one with a second click.
export function BalancesTab({ account, onChanged }: { account: Account; onChanged: () => void }) {
  const history = useApi<Snapshot[]>(`/snapshots?account_id=${account.id}`)
  const { currency } = useHousehold()
  const markets = useApi<MarketsData>(account.currency !== currency ? '/markets' : null)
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
      setError(errorText(e))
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
      setError(errorText(e))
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
              <RowTable columns={RECORD_COLUMNS} className="divide-y divide-line">
                {list.map((s) => (
                  <li key={s.id} className={clsx(ROW, 'items-center gap-y-1 py-2 text-sm')}>
                    <span className="text-ink">{longDate(s.as_of)}</span>
                    <span className={UNDER_THE_DATE}>
                      <Badge>{sourceWord(s.source)}</Badge>
                    </span>
                    <span className="figure text-right text-ink">{formatMinor(account.kind === 'liability' ? -s.amount_minor : s.amount_minor, s.currency)}</span>
                    <span className="justify-self-end">
                      <ConfirmDelete label={`Delete the balance of ${longDate(s.as_of)}`} onConfirm={() => void remove(s.id)} />
                    </span>
                  </li>
                ))}
              </RowTable>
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
        {foreign && <ForeignCard f={foreign} reporting={markets.data?.reporting_currency ?? currency} />}
      </div>
    </div>
  )
}
