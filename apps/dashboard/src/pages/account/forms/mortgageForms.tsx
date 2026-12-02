import { useState, type ChangeEvent, type FormEvent } from 'react'
import { api, ApiError } from '../../../api/client'
import { Button, ErrorText, Input, Label, Select } from '../../../components/ui'
import { isValidAmount } from '../../../lib/amount'
import { now } from '../../../lib/clock'
import { isoDate, longDate } from '../../../lib/dates'
import { formatMinor } from '../../../lib/money'
import type { Mortgage, MortgagePdfPlan } from '../../../types'

// Moved from the old Mortgages page: set-up, rate, overpayment and PDF import forms.

export const RATE = /^\d{1,3}(\.\d{1,4})?%?$/
export const BASIS_TEXT: Record<string, string> = {
  daily: 'daily, charged on the payment date',
  monthly: 'monthly (rate ÷ 12)',
  month_end: 'daily, added on the last day of the month',
}
const fail = (e: unknown) => (e instanceof ApiError ? e.message : 'Could not reach the server')

export function SetupForm({ m, onSave }: { m: Mortgage; onSave: (day: number, basis: string) => void }) {
  const [day, setDay] = useState(String(m.payment_day ?? 1))
  const [basis, setBasis] = useState<string>(m.basis ?? 'daily')
  return (
    <form
      className="flex flex-wrap items-end gap-3"
      onSubmit={(e: FormEvent) => { e.preventDefault(); onSave(Number(day), basis) }}
    >
      <Label text="Payment day (1–28)">
        <Input kind="integer" digits={2} className="w-24" value={day} onChange={(e) => setDay(e.target.value)} required />
      </Label>
      <Label text="Interest is charged">
        <Select className="w-44" value={basis} onChange={(e) => setBasis(e.target.value)}>
          <option value="daily">daily (per day)</option>
          <option value="monthly">monthly (rate ÷ 12)</option>
          <option value="month_end">daily, added on the last day of the month</option>
        </Select>
      </Label>
      <Button type="submit" variant={m.configured ? 'ghost' : 'primary'}>{m.configured ? 'Update' : 'Set up this mortgage'}</Button>
    </form>
  )
}

export function MortgageTermForm({ currency, onAdd }: { currency: string; onAdd: (b: { effective_from: string; rate: string; payment: string }) => Promise<boolean> }) {
  const [from, setFrom] = useState(() => isoDate(now()))
  const [rate, setRate] = useState('')
  const [payment, setPayment] = useState('')
  const [err, setErr] = useState<string | null>(null)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!RATE.test(rate.trim())) return setErr('Enter the rate as a percentage with up to 4 decimals, for example 3.95')
    if (!isValidAmount(payment, currency)) return setErr('Enter a valid monthly payment')
    setErr(null)
    if (await onAdd({ effective_from: from, rate: rate.trim(), payment })) {
      setRate('')
      setPayment('')
    }
  }
  return (
    <form onSubmit={submit} className="grid gap-2 medium:grid-cols-4 medium:items-end">
      <Label text="Applies from"><Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} required /></Label>
      <Label text="Rate %"><Input kind="rate" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="3.95" /></Label>
      <Label text="Monthly payment"><Input kind="money" value={payment} onChange={(e) => setPayment(e.target.value)} placeholder="1,000.00" /></Label>
      <Button type="submit">Add rate</Button>
      {err && <div className="medium:col-span-4"><ErrorText>{err}</ErrorText></div>}
    </form>
  )
}

export function OverpaymentForm({ currency, onAdd }: { currency: string; onAdd: (b: { on: string; amount: string; note: string }) => Promise<boolean> }) {
  const [on, setOn] = useState(() => isoDate(now()))
  const [amount, setAmount] = useState('')
  const [note, setNote] = useState('')
  const [err, setErr] = useState<string | null>(null)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!isValidAmount(amount, currency)) return setErr('Enter a valid amount')
    setErr(null)
    if (await onAdd({ on, amount, note })) {
      setAmount('')
      setNote('')
    }
  }
  return (
    <form onSubmit={submit} className="grid gap-2 medium:grid-cols-4 medium:items-end">
      <Label text="Date"><Input type="date" value={on} onChange={(e) => setOn(e.target.value)} required /></Label>
      <Label text="Amount"><Input kind="money" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="5,000.00" /></Label>
      <Label text="Note (optional)"><Input kind="text" value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} /></Label>
      <Button type="submit">Add overpayment</Button>
      {err && <div className="medium:col-span-4"><ErrorText>{err}</ErrorText></div>}
    </form>
  )
}

export function PdfImport({ id, currency, onDone }: { id: number; currency: string; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [plan, setPlan] = useState<MortgagePdfPlan | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [inputKey, setInputKey] = useState(0)

  async function pick(event: ChangeEvent<HTMLInputElement>) {
    const f = event.target.files?.[0] ?? null
    setFile(f)
    setPlan(null)
    setError(null)
    if (!f) return
    setBusy(true)
    try {
      setPlan(await api.upload<MortgagePdfPlan>(`/mortgages/${id}/import/preview`, f))
    } catch (e) {
      setError(fail(e))
    } finally {
      setBusy(false)
    }
  }

  async function commit() {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      await api.upload(`/mortgages/${id}/import/commit`, file)
      setPlan(null)
      setFile(null)
      setInputKey((k) => k + 1)
      onDone()
    } catch (e) {
      setError(fail(e))
    } finally {
      setBusy(false)
    }
  }

  const n = plan?.new_snapshots.length ?? 0
  return (
    <div className="mt-4 border-t border-line pt-3">
      <Label text="Import from a bank PDF (Barclays mortgage summary or Lloyds account page)">
        <input key={inputKey} type="file" accept=".pdf,application/pdf" onChange={(e) => void pick(e)} className="block text-sm text-ink" />
      </Label>
      {error && <ErrorText>{error}</ErrorText>}
      {plan && (
        <div className="mt-2 space-y-1 text-sm text-ink">
          <p>{`${plan.lender === 'lloyds' ? 'Lloyds' : 'Barclays'} PDF dated ${longDate(plan.as_of)}: balance ${formatMinor(plan.balance_minor, currency)}, payment ${formatMinor(plan.payment_minor, currency)} a month, rate ${plan.rate}%.`}</p>
          <p className="text-muted">{`${n} new ${n === 1 ? 'balance' : 'balances'} to record, ${plan.matching_snapshots} already stored.`}</p>
          {plan.configure && <p className="text-muted">{`Will set payment day ${plan.configure.payment_day}, interest ${BASIS_TEXT[plan.configure.basis] ?? plan.configure.basis}.`}</p>}
          {plan.terms.length > 0 && (
            <ul className="text-muted">
              {plan.terms.map((t) => (
                <li key={t.effective_from}>{`From ${longDate(t.effective_from)}: ${t.rate}% · ${formatMinor(t.payment_minor, currency)} a month${t.status === 'new' ? '' : ` (${t.status})`}`}</li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted">The rate shown is the one on the page; it is applied to every period listed.</p>
          {plan.conflicts.map((c) => <p key={c} role="alert" className="text-danger">{c}. Delete the stored value first if the PDF is right.</p>)}
          <Button onClick={() => void commit()} disabled={!plan.can_commit || busy}>Import</Button>
        </div>
      )}
    </div>
  )
}
