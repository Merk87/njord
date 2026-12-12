import { useState, type FormEvent } from 'react'
import { api, errorText } from '../../api/client'
import { Badge, Button, Card, ConfirmDelete, ErrorState, ErrorText, Input, Label, Modal, ROW, RowTable, Select, SkeletonRows } from '../../components/ui'
import { isValidAmount } from '../../lib/amount'
import { now } from '../../lib/clock'
import { isoDate, longDate } from '../../lib/dates'
import { formatMinor, plainAmount } from '../../lib/money'
import { evenShares, parsePercent } from '../../lib/shares'
import { useApi } from '../../lib/useApi'
import { useHousehold } from '../../lib/household'
import type { Account, Flow, Member } from '../../types'

const EVERYONE = 'everyone'
const EVERY = { monthly: 'Monthly', quarterly: 'Every quarter', annual: 'Every year' } as const

export default function Flows({ adding, onAdding }: { adding: boolean; onAdding: (on: boolean) => void }) {
  const flows = useApi<Flow[]>('/flows')
  const accounts = useApi<Account[]>('/accounts')
  const members = useApi<Member[]>('/members')
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setError(null)
    try {
      await action()
      flows.reload()
      return true
    } catch (e) {
      setError(errorText(e))
      return false
    }
  }

  const list = Array.isArray(flows.data) ? flows.data : null
  const out = list?.filter((f) => f.direction === 'out').length ?? 0
  const into = list?.filter((f) => f.direction === 'in').length ?? 0
  return (
    <Card title="Scheduled money" subtitle={list ? `${out} out, ${into} in` : undefined}>
      <p className="mb-3 text-small text-muted">
        Recurring amounts the forecast and the cash plan should include: a monthly top-up, or income that never shows in a bank account, such as rent paid in cash. Mark a month as received to record what actually arrived.
      </p>
      {error && <ErrorText>{error}</ErrorText>}
      {flows.error && !list && <ErrorState onRetry={flows.reload} />}
      {!list && !flows.error && <SkeletonRows rows={3} />}
      {/* What and when, the amount, Delete; the months under each, across the whole row. */}
      <RowTable columns="grid-cols-[minmax(0,1fr)_auto_auto]" className="divide-y divide-line">
        {list?.map((f) => (
          <li key={f.id} className={`${ROW} items-center py-3 text-sm`}>
            <div className="min-w-0">
              <span className="font-semibold text-ink">{f.name}</span>{' '}
              <Badge tone={f.direction === 'in' ? 'ok' : 'neutral'}>{f.direction === 'in' ? 'money in' : 'money out'}</Badge>
              <div className="text-small text-muted">
                {`${EVERY[f.frequency]} on day ${f.day}, from ${longDate(f.start_date)}${f.end_date ? ` to ${longDate(f.end_date)}` : ''}`}
                {' · '}
                {f.account_name ? `Into ${f.account_name}` : `Not in any account · ${f.owners.map((o) => `${o.member_name} ${o.share_bp / 100}%`).join(', ')}`}
              </div>
            </div>
            <span className={`figure text-right ${f.direction === 'in' ? 'text-ok' : 'text-ink'}`}>{formatMinor(f.direction === 'in' ? f.amount_minor : -f.amount_minor, f.currency, { sign: f.direction === 'in' })}</span>
            <span className="justify-self-end">
              <ConfirmDelete label={`Delete ${f.name}`} onConfirm={() => void run(() => api.delete(`/flows/${f.id}`))} />
            </span>
            <ul className="col-span-full mt-2 flex flex-wrap gap-2">
              {f.recent.map((r) => (
                <li key={r.period} className="rounded-control border border-line px-2 py-1 text-label">
                  <span className="mr-2 text-muted">{r.period}</span>
                  {r.actual_minor !== null ? (
                    <>
                      <span className="text-ok">{`received ${formatMinor(r.actual_minor, f.currency)}`}</span>
                      <button className="ml-2 text-muted underline" aria-label={`Undo ${f.name} ${r.period}`} onClick={() => void run(() => api.delete(`/flows/${f.id}/entries/${r.period}`))}>undo</button>
                    </>
                  ) : (
                    <button className="text-accent underline" aria-label={`Mark ${f.name} ${r.period} received`} onClick={() => void run(() => api.put(`/flows/${f.id}/entries/${r.period}`, { amount: plainAmount(r.planned_minor ?? f.amount_minor, f.currency) }))}>
                      {`planned ${formatMinor(r.planned_minor ?? 0, f.currency)} · mark received`}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </li>
        ))}
        {list?.length === 0 && <li className="col-span-full py-2 text-sm text-muted">Nothing scheduled yet.</li>}
      </RowTable>
      {adding && (
        <Modal title="Add scheduled money" onClose={() => onAdding(false)} wide>
          <AddFlow accounts={accounts.data ?? []} members={members.data ?? []} onSubmit={async (b) => { const ok = await run(() => api.post('/flows', b)); if (ok) onAdding(false); return ok }} />
        </Modal>
      )}
    </Card>
  )
}

function AddFlow({ accounts, members, onSubmit }: { accounts: Account[]; members: Member[]; onSubmit: (b: unknown) => Promise<boolean> }) {
  const [name, setName] = useState('')
  const [direction, setDirection] = useState('in')
  const [amount, setAmount] = useState('')
  const [frequency, setFrequency] = useState('monthly')
  const [day, setDay] = useState('1')
  const [start, setStart] = useState(() => isoDate(now()))
  const [end, setEnd] = useState('')
  const [target, setTarget] = useState('none')
  const [who, setWho] = useState(EVERYONE)
  const [error, setError] = useState<string | null>(null)
  const { currency: general } = useHousehold()
  const places = accounts.filter((a) => a.kind === 'asset' && a.status === 'active')
  // A flow is in the currency of the account it goes into; money in no account is in the general one.
  const currency = places.find((a) => String(a.id) === target)?.currency ?? general

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return setError('Give it a name')
    if (!isValidAmount(amount, currency)) return setError(`Enter a valid amount in ${currency}`)
    let owners: { member_id: number; share_bp: number }[] | null = null
    if (target === 'none') {
      if (who === EVERYONE) {
        const shares = evenShares(members.length)
        owners = members.map((m, i) => ({ member_id: m.id, share_bp: parsePercent(shares[i]) ?? 0 }))
      } else {
        owners = [{ member_id: Number(who), share_bp: 10000 }]
      }
    }
    setError(null)
    const ok = await onSubmit({
      name, direction, amount, currency, frequency, day: Number(day), start_date: start,
      end_date: end || null, account_id: target === 'none' ? null : Number(target), owners,
    })
    if (ok) {
      setName('')
      setAmount('')
    }
  }

  return (
    <form onSubmit={submit} className="mt-4 grid gap-3 border-t border-line pt-4 sm:grid-cols-2 lg:grid-cols-4 lg:items-end">
      <Label text="Name"><Input kind="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="Rent received" maxLength={120} /></Label>
      <Label text="Direction">
        <Select value={direction} onChange={(e) => setDirection(e.target.value)}>
          <option value="in">Money in</option>
          <option value="out">Money out</option>
        </Select>
      </Label>
      <Label text={`Amount (${currency})`}><Input kind="money" currency={currency} value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="650.00" /></Label>
      <Label text="Repeats">
        <Select value={frequency} onChange={(e) => setFrequency(e.target.value)}>
          <option value="monthly">Monthly</option>
          <option value="quarterly">Quarterly</option>
          <option value="annual">Yearly</option>
        </Select>
      </Label>
      <Label text="Day of month (1–28)"><Input kind="integer" digits={2} value={day} onChange={(e) => setDay(e.target.value)} /></Label>
      <Label text="Starts"><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} required /></Label>
      <Label text="Ends (optional)"><Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Label>
      <Label text="Where it goes">
        <Select value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="none">Not in any account (cash)</option>
          {places.map((a) => <option key={a.id} value={a.id}>{`${a.name} (${a.institution})`}</option>)}
        </Select>
      </Label>
      {target === 'none' && (
        <Label text="Whose is it">
          <Select value={who} onChange={(e) => setWho(e.target.value)}>
            <option value={EVERYONE}>Shared equally</option>
            {members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </Select>
        </Label>
      )}
      <Button type="submit">Add</Button>
      {error && <div className="sm:col-span-2 lg:col-span-4"><ErrorText>{error}</ErrorText></div>}
    </form>
  )
}
