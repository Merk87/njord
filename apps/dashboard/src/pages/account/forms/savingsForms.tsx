import { useState, type FormEvent } from 'react'
import { Button, ErrorText, Input, Label } from '../../../components/ui'
import { now } from '../../../lib/clock'
import { isoDate } from '../../../lib/dates'

// Moved from the old Savings page: the rate form.
const RATE = /^\d{1,3}(\.\d{1,4})?%?$/

export function SavingsTermForm({ onAdd }: { onAdd: (b: { effective_from: string; rate: string; fixed_until: string | null }) => Promise<boolean> }) {
  const [from, setFrom] = useState(() => isoDate(now()))
  const [rate, setRate] = useState('')
  const [until, setUntil] = useState('')
  const [err, setErr] = useState<string | null>(null)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!RATE.test(rate.trim())) return setErr('Enter the rate as a percentage with up to 4 decimals, for example 4.25')
    if (until && until < from) return setErr('The fixed rate cannot end before it starts')
    setErr(null)
    if (await onAdd({ effective_from: from, rate: rate.trim(), fixed_until: until || null })) {
      setRate('')
      setUntil('')
    }
  }
  return (
    <form onSubmit={submit} className="grid gap-2 medium:grid-cols-4 medium:items-end">
      <Label text="Applies from"><Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} required /></Label>
      <Label text="Rate % (AER)"><Input kind="rate" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="4.25" /></Label>
      <Label text="Fixed until (optional)"><Input type="date" value={until} onChange={(e) => setUntil(e.target.value)} /></Label>
      <Button type="submit">Add rate</Button>
      {err && <div className="medium:col-span-4"><ErrorText>{err}</ErrorText></div>}
    </form>
  )
}
