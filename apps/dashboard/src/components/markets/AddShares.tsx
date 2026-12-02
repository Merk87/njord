import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '../../api/client'
import { now } from '../../lib/clock'
import { isoDate, longDate } from '../../lib/dates'
import { Button, ErrorText, Input, Label, Select } from '../ui'

type Mode = 'buy' | 'sell' | 'unvested' | 'schedule'
interface Block { on: string; shares: string; vested: boolean }
const fail = (e: unknown) => (e instanceof ApiError ? e.message : 'Could not reach the server')

function Choice({ name, value, label, checked, onChange }: { name: string; value: string; label: string; checked: boolean; onChange: () => void }) {
  return (
    <label className={`cursor-pointer rounded-full border px-3 py-1 text-sm ${checked ? 'border-accent bg-surface-2 text-ink' : 'border-line text-muted hover:text-ink'}`}>
      <input type="radio" name={name} value={value} checked={checked} onChange={onChange} className="sr-only" />
      {label}
    </label>
  )
}

// One form for everything: a purchase, a sale, a vest, shares still to vest, or a whole vesting
// schedule split into blocks. What you pick decides which fields appear; one button adds it.
export default function AddShares({ places, onAdded, onClose }: { places: { id: number; name: string; currency: string }[]; onAdded: () => void; onClose: () => void }) {
  const [f, setF] = useState({
    account_id: '', ticker: '', kind: 'open_market', mode: 'buy' as Mode, shares: '', date: isoDate(now()),
    price: '', grant_date: '', grant_price: '', every: '12', split: 'equal', blocks: '3', percents: '',
  })
  const [lots, setLots] = useState<Block[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }))
  const rsu = f.kind === 'rsu'
  const schedule = f.mode === 'schedule'
  const unvested = f.mode === 'unvested'
  const today = isoDate(now())

  const grant = rsu && f.mode !== 'sell'
  const grantBody = { grant_date: grant && f.grant_date ? f.grant_date : undefined, grant_price: grant && f.grant_price.trim() ? f.grant_price.trim() : undefined }
  const split = f.split === 'percents' ? { percents: f.percents.split(',').map((p) => p.trim()).filter(Boolean) } : { blocks: Number(f.blocks) }
  const base = f.account_id !== '' && f.ticker.trim() !== '' && f.shares.trim() !== ''
  const previewBody = { total: f.shares.trim(), first_vest: f.date, every_months: Number(f.every), ...split, ...grantBody }
  const key = JSON.stringify(previewBody)
  const wantsPreview = schedule && base && f.date !== '' && (split.percents ? split.percents.length > 0 : Number(f.blocks) >= 1)

  useEffect(() => {
    if (!wantsPreview) {
      setLots(null)
      return
    }
    let current = true
    api.post<{ lots: Block[] }>('/markets/packages/preview', previewBody)
      .then((r) => { if (current) { setLots(r.lots); setError(null) } })
      .catch((e) => { if (current) { setLots(null); setError(fail(e)) } })
    return () => { current = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, wantsPreview])

  function pick(kind: string) {
    set({ kind, mode: 'buy' })
    setLots(null)
    setError(null)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    const account_id = Number(f.account_id)
    const ticker = f.ticker.trim().toUpperCase()
    if (unvested && f.date <= today) {
      setError('A vest date must be after today. Use Vested for shares you already have.')
      return
    }
    if (rsu && f.mode === 'buy' && f.date > today) {
      setError('That date is in the future: choose Unvested for shares that have not vested yet.')
      return
    }
    setBusy(true)
    try {
      if (schedule) {
        await api.post('/markets/packages', { ...previewBody, account_id, ticker })
      } else {
        await api.post('/markets/positions', {
          account_id, ticker, as_of: f.date, shares: f.shares.trim(), kind: f.kind, side: f.mode === 'sell' ? 'sell' : 'buy',
          price: !unvested && f.price.trim() ? f.price.trim() : undefined,
          ...grantBody,
        })
      }
      onAdded()
    } catch (err) {
      setError(fail(err))
    } finally {
      setBusy(false)
    }
  }

  const modes: [Mode, string][] = rsu
    ? [['buy', 'Vested'], ['unvested', 'Unvested'], ['sell', 'Sold'], ['schedule', 'Vesting schedule']]
    : [['buy', 'Bought'], ['sell', 'Sold']]
  const ready = schedule ? lots !== null : base && f.date !== ''

  return (
    <form onSubmit={submit} className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2">
        <Label text="Account">
          <Select value={f.account_id} onChange={(e) => set({ account_id: e.target.value })} required>
            <option value="">Choose…</option>
            {places.map((a) => <option key={a.id} value={a.id}>{`${a.name} (${a.currency})`}</option>)}
          </Select>
        </Label>
        <Label text="Ticker"><Input kind="ticker" value={f.ticker} onChange={(e) => set({ ticker: e.target.value })} placeholder="ACME" /></Label>
      </div>

      <fieldset className="space-y-2">
        <legend className="mb-1 text-[13px] font-medium text-muted">Kind of shares</legend>
        <div className="flex flex-wrap gap-2">
          <Choice name="kind" value="open_market" label="Open market" checked={!rsu} onChange={() => pick('open_market')} />
          <Choice name="kind" value="rsu" label="RSU" checked={rsu} onChange={() => pick('rsu')} />
        </div>
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="mb-1 text-[13px] font-medium text-muted">What happened</legend>
        <div className="flex flex-wrap gap-2">
          {modes.map(([value, label]) => <Choice key={value} name="mode" value={value} label={label} checked={f.mode === value} onChange={() => { set({ mode: value }); setLots(null); setError(null) }} />)}
        </div>
      </fieldset>

      <div className="grid gap-3 sm:grid-cols-2">
        <Label text={schedule ? 'Total shares' : 'Shares'}><Input kind="quantity" value={f.shares} onChange={(e) => set({ shares: e.target.value })} placeholder="120.5" /></Label>
        <Label text={schedule ? 'First vest' : unvested ? 'Vest date' : 'Date'}><Input type="date" value={f.date} onChange={(e) => set({ date: e.target.value })} required /></Label>
        {!schedule && !unvested && (
          <Label text="Price per share"><Input kind="quantity" value={f.price} onChange={(e) => set({ price: e.target.value })} placeholder="that day's close" /></Label>
        )}
        {grant && (
          <>
            <Label text="Grant date"><Input type="date" value={f.grant_date} onChange={(e) => set({ grant_date: e.target.value })} /></Label>
            <Label text="Grant price"><Input kind="quantity" value={f.grant_price} onChange={(e) => set({ grant_price: e.target.value })} placeholder="price at grant" /></Label>
          </>
        )}
        {schedule && (
          <>
            <Label text="Every">
              <Select value={f.every} onChange={(e) => set({ every: e.target.value })}>
                <option value="1">Month</option>
                <option value="3">3 months</option>
                <option value="6">6 months</option>
                <option value="12">Year</option>
              </Select>
            </Label>
            <Label text="Split">
              <Select value={f.split} onChange={(e) => set({ split: e.target.value })}>
                <option value="equal">Equal blocks</option>
                <option value="percents">Percentages</option>
              </Select>
            </Label>
            {f.split === 'equal' ? (
              <Label text="Blocks"><Input kind="integer" digits={2} value={f.blocks} onChange={(e) => set({ blocks: e.target.value })} /></Label>
            ) : (
              <Label text="Percentages"><Input kind="percentList" value={f.percents} onChange={(e) => set({ percents: e.target.value })} placeholder="25, 25, 50" /></Label>
            )}
          </>
        )}
      </div>

      {schedule && lots && (
        <table aria-label="Vesting blocks" className="w-full text-left text-sm tabular-nums">
          <thead><tr className="text-muted">{['Vest date', 'Shares', 'Status'].map((h) => <th key={h} scope="col" className="py-1 pr-3 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {lots.map((l) => (
              <tr key={l.on} className="border-t border-line">
                <td className="py-1.5 pr-3">{longDate(l.on)}</td>
                <td className="py-1.5 pr-3">{l.shares}</td>
                <td className="py-1.5 pr-3 text-muted">{l.vested ? 'Vested' : 'Unvested'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {schedule && <p className="text-xs text-muted">Every block but the last is rounded down and the last takes the remainder, so the blocks add up to the package exactly.</p>}
      {unvested && <p className="text-xs text-muted">Shares that have not vested are not yours yet: they show under the next vests and only count once the vest date arrives.</p>}

      {error && <ErrorText>{error}</ErrorText>}
      <div className="flex justify-end gap-2 border-t border-line pt-4">
        <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
        <Button type="submit" disabled={busy || !ready}>{schedule && lots ? `Add ${lots.length} lots` : 'Add'}</Button>
      </div>
    </form>
  )
}
