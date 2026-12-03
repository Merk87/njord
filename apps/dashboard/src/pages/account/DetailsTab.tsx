import { useState } from 'react'
import { api, errorText } from '../../api/client'
import OwnerShares, { isCompleteOwnership, type ShareValues } from '../../components/OwnerShares'
import { Badge, Button, Card, ConfirmDelete, ErrorText, Select } from '../../components/ui'
import { now } from '../../lib/clock'
import { isoDate, longDate } from '../../lib/dates'
import { typeLabel } from '../../lib/labels'
import { CURRENCIES, formatMinor } from '../../lib/money'
import { bpToPercent } from '../../lib/shares'
import { useApi } from '../../lib/useApi'
import type { Account, Member, SavingsAccount } from '../../types'
import { DeleteDialog, ownersPayload } from './forms/accountForms'
import { SavingsTermForm } from './forms/savingsForms'

const SAVINGS = ['savings', 'cash_isa']

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-small text-muted">{label}</dt>
      <dd className="text-sm text-ink">{value}</dd>
    </div>
  )
}

// Details: what the account is, who owns it and in what shares, its savings rates, and closing or
// deleting it.
export function DetailsTab({ account, members, onChanged, onDeleted }: { account: Account; members: Member[]; onChanged: () => void; onDeleted: () => void }) {
  const [shares, setShares] = useState<ShareValues | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  const savings = useApi<SavingsAccount[]>(SAVINGS.includes(account.type) ? '/savings' : null)
  const sv = Array.isArray(savings.data) ? savings.data.find((s) => s.account_id === account.id) : undefined
  const current = Object.fromEntries(members.map((m) => [m.id, bpToPercent(account.owners.find((o) => o.member_id === m.id)?.share_bp ?? 0)]))
  const values = shares ?? current

  async function run(action: () => Promise<unknown>, done?: string): Promise<boolean> {
    setError(null)
    setSaid(null)
    try {
      await action()
      if (done) setSaid(done)
      savings.reload()
      onChanged()
      return true
    } catch (e) {
      setError(errorText(e))
      return false
    }
  }

  return (
    <div className="grid grid-cols-12 gap-4">
      <div className="col-span-12 space-y-4 large:col-span-7">
        <Card title="About this account">
          <dl className="grid grid-cols-2 gap-3 medium:grid-cols-4">
            <Fact label="Institution" value={account.institution} />
            <Fact label="Type" value={typeLabel(account.type)} />
            <Fact label="Currency" value={account.currency} />
            <Fact label="Counts as" value={account.kind === 'liability' ? 'Owed' : account.liquid ? 'Ready money' : 'Long term'} />
          </dl>
          <CurrencyChange current={account.currency} onChange={(currency) => run(() => api.put(`/accounts/${account.id}/currency`, { currency }), `The account is now in ${currency}.`)} />
        </Card>
        <Card title="Owners and shares">
          <OwnerShares members={members} values={values} onChange={setShares} />
          <div className="mt-3 flex items-center gap-2">
            <Button disabled={!shares || !isCompleteOwnership(values) || account.status !== 'active'} onClick={() => void run(() => api.put(`/accounts/${account.id}/owners`, { owners: ownersPayload(values) }), 'Shares saved.').then((ok) => ok && setShares(null))}>
              Save shares
            </Button>
            {shares && (
              <Button variant="ghost" onClick={() => setShares(null)}>
                Cancel
              </Button>
            )}
          </div>
        </Card>
        {sv && (
          <Card title="Rates" action={sv.maturing_soon && sv.current?.days_left !== null && sv.current?.days_left !== undefined ? <Badge tone="warn">{`fixed rate ends in ${sv.current.days_left} ${sv.current.days_left === 1 ? 'day' : 'days'}`}</Badge> : undefined}>
            {sv.current ? (
              <p className="mb-3 text-sm text-ink">
                {sv.current.rate}% AER{sv.current.fixed_until ? `, fixed until ${longDate(sv.current.fixed_until)}` : ', no end date'}.
                {sv.balance && ` Interest since ${longDate(sv.balance.as_of)} (estimate): ${formatMinor(sv.accrued_minor, sv.currency)}.`}
              </p>
            ) : (
              <p className="mb-3 text-sm text-warn">No rate yet, so no interest is estimated or forecast for this account.</p>
            )}
            <SavingsTermForm onAdd={(body) => run(() => api.post(`/savings/${account.id}/terms`, body))} />
            <ul className="mt-2 divide-y divide-line">
              {sv.terms.map((t) => (
                <li key={t.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                  <span>{`From ${longDate(t.effective_from)}: ${t.rate}% AER${t.fixed_until ? `, fixed until ${longDate(t.fixed_until)}` : ''}`}</span>
                  <ConfirmDelete label={`Delete rate from ${longDate(t.effective_from)}`} onConfirm={() => void run(() => api.delete(`/savings/${account.id}/terms/${t.id}`))} />
                </li>
              ))}
            </ul>
          </Card>
        )}
        {error && <ErrorText>{error}</ErrorText>}
        {said && (
          <p role="status" className="text-sm text-ok">
            {said}
          </p>
        )}
      </div>
      <div className="col-span-12 space-y-4 large:col-span-5">
        <Card title="Close or delete">
          {account.status === 'closed' ? (
            <p className="text-sm text-ink">
              <Badge>Closed</Badge> <span className="ml-2">{account.closed_on ? `Closed on ${longDate(account.closed_on)}.` : 'Closed.'} Its history stays.</span>
            </p>
          ) : (
            <>
              <p className="text-sm text-muted">Closing keeps the history and stops the account counting from today.</p>
              <div className="mt-2 flex gap-2">
                {confirming ? (
                  <>
                    <Button variant="danger" onClick={() => void run(() => api.post(`/accounts/${account.id}/close`, { on: isoDate(now()) }), 'Account closed.').then(() => setConfirming(false))}>
                      Confirm close
                    </Button>
                    <Button variant="ghost" onClick={() => setConfirming(false)}>
                      Cancel
                    </Button>
                  </>
                ) : (
                  <Button variant="ghost" onClick={() => setConfirming(true)}>
                    Close account
                  </Button>
                )}
              </div>
            </>
          )}
          <p className="mt-4 text-sm text-muted">Deleting erases every balance and transaction of this account. Use it only for an account that should never have been there.</p>
          <Button variant="danger" className="mt-2" aria-label={`Delete ${account.name}`} onClick={() => setDeleting(true)}>
            Delete account
          </Button>
        </Card>
      </div>
      {deleting && <DeleteDialog account={account} onClose={() => setDeleting(false)} onDeleted={() => { setDeleting(false); onDeleted() }} />}
    </div>
  )
}

// An account's currency changes only while it holds nothing; the server says why when it cannot.
function CurrencyChange({ current, onChange }: { current: string; onChange: (currency: string) => Promise<boolean> }) {
  const [currency, setCurrency] = useState(current)
  return (
    <div className="mt-4 border-t border-line pt-4">
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Currency of this account" value={currency} onChange={(e) => setCurrency(e.target.value)} className="w-28">
          {CURRENCIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </Select>
        <Button variant="ghost" disabled={currency === current} onClick={() => void onChange(currency)}>
          Change currency
        </Button>
      </div>
      <p className="mt-1 text-small text-muted">Only while the account holds no balances, payments, shares or rates. After that, add a new account in the other currency.</p>
    </div>
  )
}
