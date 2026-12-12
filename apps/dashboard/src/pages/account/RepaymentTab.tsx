import { useEffect, useState } from 'react'
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, errorText } from '../../api/client'
import { DataTable, TableToggle, useTableView } from '../../components/charts/TableView'
import { Badge, Button, Card, ConfirmDelete, ErrorState, ErrorText, Input, Modal, ROW, RowTable, Skeleton } from '../../components/ui'
import { isValidAmount } from '../../lib/amount'
import { longDate, monthName } from '../../lib/dates'
import { formatMinor, formatWhole } from '../../lib/money'
import { useReducedMotion } from '../../lib/motion'
import { useApi } from '../../lib/useApi'
import { usePalette } from '../../theme'
import type { Account, Mortgage, ScheduleRow } from '../../types'
import { MortgageTermForm, OverpaymentForm, PdfImport, SetupForm } from './forms/mortgageForms'
import { tooltipStyle } from '../../components/charts/common'

const STATEMENT_TOLERANCE = 1000 // £10: a projection this close to the statement agrees
// Rates and Overpayments sit one under the other: what and when, the figure, Delete. The figure has a
// fixed track so the two lists line up.
const TERM_COLUMNS = 'grid-cols-[minmax(0,1fr)_8rem_auto]'
const TERM_ROW = `${ROW} items-center py-2 text-sm`

const ordinal = (n: number) => `${n}${n % 10 === 1 && n !== 11 ? 'st' : n % 10 === 2 && n !== 12 ? 'nd' : n % 10 === 3 && n !== 13 ? 'rd' : 'th'}`
function timeLeft(months: number | null) {
  if (months === null) return ''
  const y = Math.floor(months / 12)
  const m = months % 12
  return [y ? `${y} ${y === 1 ? 'year' : 'years'}` : '', m ? `${m} ${m === 1 ? 'month' : 'months'}` : ''].filter(Boolean).join(' ') + ' left'
}
const monthYearShort = (iso: string) => `${monthName(iso).slice(0, 3)} ${iso.slice(0, 4)}`

// Points every three months, so a 25-year line stays light.
const thin = (rows: ScheduleRow[]) => rows.filter((_, i) => i % 3 === 2 || i === rows.length - 1)

function Fact({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-tile-compact bg-surface p-4 shadow-tile">
      <p className="text-small text-muted">{label}</p>
      <p className="figure mt-1 text-question text-ink">{value}</p>
      {hint && <p className="text-small text-muted">{hint}</p>}
    </div>
  )
}

// Repayment (the old Mortgages page for one account): the figures, the projected balance with a
// what-if overpayment, the statement check, and the rates and overpayments that drive it.
export function RepaymentTab({ account, onChanged }: { account: Account; onChanged: () => void }) {
  const p = usePalette()
  const reduced = useReducedMotion()
  const [extra, setExtra] = useState('200.00')
  const [asked, setAsked] = useState('200.00')
  useEffect(() => {
    const t = setTimeout(() => setAsked(extra.trim()), 400)
    return () => clearTimeout(t)
  }, [extra])
  const valid = asked !== '' && isValidAmount(asked, account.currency) && Number(asked.replace(/,/g, '')) > 0
  const res = useApi<Mortgage>(`/mortgages/${account.id}${valid ? `?extra_monthly=${encodeURIComponent(asked.replace(/,/g, ''))}` : ''}`)
  const [error, setError] = useState<string | null>(null)
  const [dialog, setDialog] = useState<'rate' | 'overpayment' | null>(null)
  const [table, setTable] = useTableView(`mortgage-${account.id}`)
  const m = res.data && 'terms' in res.data ? res.data : null

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setError(null)
    try {
      await action()
      res.reload()
      onChanged()
      return true
    } catch (e) {
      setError(errorText(e))
      return false
    }
  }

  if (!m) return res.error ? <ErrorState onRetry={res.reload} /> : <Skeleton className="h-72" />
  const s = m.summary
  const c = m.currency
  const term = m.terms[0]
  const planned = m.anchor ? [{ date: m.anchor.as_of, planned: m.anchor.balance_minor }, ...thin(m.schedule ?? []).map((r) => ({ date: r.end, planned: r.closing_minor }))] : []
  const whatIf = new Map(m.what_if ? thin(m.what_if.schedule).map((r) => [r.end, r.closing_minor]) : [])
  const data = planned.map((d, i) => ({ ...d, what: i === 0 ? d.planned : (whatIf.get(d.date) ?? (m.what_if ? 0 : undefined)) }))
  const drift = m.drift[m.drift.length - 1]
  const w = m.what_if

  return (
    <div className="space-y-4">
      {error && <ErrorText>{error}</ErrorText>}
      {!m.configured && (
        <Card title="Set up this mortgage">
          <p className="mb-3 text-sm text-muted">Tell Njord when the payment goes out and how interest is charged; then add the rate and payment.</p>
          <SetupForm m={m} onSave={(payment_day, basis) => void run(() => api.put(`/mortgages/${account.id}`, { payment_day, basis }))} />
        </Card>
      )}
      {!m.anchor && <p className="text-sm text-warn">No balance yet. Record one on the Balances tab or close a month in the Inbox; the projection starts from the latest balance.</p>}
      {s && (
        <div className="grid grid-cols-2 gap-3 large:grid-cols-4">
          <Fact label="Rate" value={s.current_rate ? `${s.current_rate}%` : '–'} hint={term ? `from ${longDate(term.effective_from)}` : undefined} />
          <Fact label="Monthly payment" value={s.current_payment_minor !== null ? formatWhole(s.current_payment_minor, c) : '–'} hint={m.payment_day ? `on the ${ordinal(m.payment_day)}` : undefined} />
          <Fact label="Paid off" value={s.repaid_on ? monthYearShort(s.repaid_on) : 'Not within 50 years'} hint={timeLeft(s.months_left)} />
          <Fact label="Interest still to pay" value={formatWhole(s.total_interest_minor, c)} hint="at today’s rate" />
        </div>
      )}
      {s?.warnings.map((x) => (
        <p key={x} role="alert" className="text-sm text-warn">
          {x}
        </p>
      ))}

      <div className="grid grid-cols-12 gap-4">
        <div className="col-span-12 large:col-span-8">
          <Card title="Projected balance" subtitle="Projection, not a statement">
            {data.length > 1 && !table && (
              <div role="img" aria-label={`Projected balance owed, paid off ${s?.repaid_on ? monthYearShort(s.repaid_on) : 'not within 50 years'}${w ? `; with ${formatWhole(w.extra_monthly_minor, c)} a month extra, ${w.repaid_on ? monthYearShort(w.repaid_on) : 'later'}` : ''}`}>
                <ResponsiveContainer width="100%" height={240} initialDimension={{ width: 640, height: 240 }}>
                  <LineChart data={data} margin={{ top: 8, right: 8, left: 4, bottom: 0 }}>
                    <XAxis dataKey="date" tickFormatter={(d) => String(d).slice(0, 4)} stroke={p.muted} tick={{ fill: p.muted, fontSize: 12 }} minTickGap={48} tickLine={false} />
                    <YAxis hide />
                    <Tooltip formatter={(v) => formatMinor(Number(v), c)} labelFormatter={(l) => longDate(String(l))} {...tooltipStyle(p)} />
                    <Line type="monotone" dataKey="planned" name="As planned" stroke={p.assets} strokeWidth={2.5} dot={false} isAnimationActive={!reduced} />
                    {w && <Line type="monotone" dataKey="what" name="With the extra" stroke={p.ok} strokeWidth={2.5} strokeDasharray="6 5" dot={false} isAnimationActive={!reduced} />}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
            {table && (
              <DataTable
                className="max-h-72 overflow-y-auto"
                caption="Projected balance"
                columns={['Date', 'As planned', ...(w ? ['With the extra'] : [])]}
                rows={data.map((d) => [longDate(d.date), formatMinor(d.planned, c), ...(w ? [d.what !== undefined ? formatMinor(d.what, c) : '–'] : [])])}
              />
            )}
            <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-small text-muted">
              <span>Solid: as planned.</span>
              {w && (
                <span className="text-ok">
                  Dashed: with {formatWhole(w.extra_monthly_minor, c)} a month extra, paid off {w.repaid_on ? w.repaid_on.slice(0, 4) : 'later'}, {formatWhole(w.interest_saved_minor, c)} less interest.
                </span>
              )}
            </p>
            <div className="mt-3 flex flex-wrap items-end gap-3 border-t border-line pt-3">
              <label className="text-sm text-ink">
                <span className="mb-1 block">Try an overpayment a month</span>
                <Input kind="money" currency={c} className="w-32" value={extra} onChange={(e) => setExtra(e.target.value)} aria-describedby="what-if-note" />
              </label>
              <Button variant="ghost" onClick={() => setDialog('overpayment')}>
                Add as a real overpayment
              </Button>
              <TableToggle on={table} onChange={setTable} />
            </div>
            <p id="what-if-note" className="mt-1 text-label text-muted">
              Trying a figure changes nothing; only “Add as a real overpayment” records one.
            </p>
          </Card>
        </div>
        <div className="col-span-12 space-y-4 large:col-span-4">
          {drift && (
            <Card title="Statement check">
              <p className="flex items-start gap-2 text-sm text-ink">
                {Math.abs(drift.difference_minor) <= STATEMENT_TOLERANCE ? <Badge tone="ok">Agrees</Badge> : <Badge tone="warn">Differs</Badge>}
                <span>
                  The {monthName(drift.to_date)} balance is {Math.abs(drift.difference_minor) <= STATEMENT_TOLERANCE ? 'within' : 'off by'} {formatWhole(Math.abs(drift.difference_minor), c)} of what Njord worked out.
                </span>
              </p>
            </Card>
          )}
          <Card title="Rates and payments">
            <RowTable columns={TERM_COLUMNS} className="divide-y divide-line">
              {m.terms.map((t) => (
                <li key={t.id} className={TERM_ROW}>
                  <span className="min-w-0 text-ink">From {longDate(t.effective_from)}</span>
                  <span className="figure text-right text-ink">
                    {t.rate}%, {formatWhole(t.payment_minor, c)}
                  </span>
                  <span className="justify-self-end">
                    <ConfirmDelete label={`Delete rate from ${longDate(t.effective_from)}`} onConfirm={() => void run(() => api.delete(`/mortgages/${account.id}/terms/${t.id}`))} />
                  </span>
                </li>
              ))}
            </RowTable>
            <Button variant="ghost" className="mt-2 w-full" onClick={() => setDialog('rate')} disabled={!m.configured}>
              Add a rate change
            </Button>
          </Card>
          <Card title="Overpayments" subtitle={m.overpaid_this_year_minor !== undefined ? `${formatWhole(m.overpaid_this_year_minor, c)} this year` : undefined}>
            {m.overpayments.length === 0 ? (
              <p className="text-sm text-muted">None yet. An overpayment lowers the balance from its date and keeps the payment, so the mortgage ends sooner.</p>
            ) : (
              <RowTable columns={TERM_COLUMNS} className="divide-y divide-line">
                {m.overpayments.map((o) => (
                  <li key={o.id} className={TERM_ROW}>
                    <span className="min-w-0 text-ink">
                      {longDate(o.on)}
                      {o.note ? <span className="text-muted"> ({o.note})</span> : null}
                    </span>
                    <span className="figure text-right text-ink">{formatMinor(o.amount_minor, c)}</span>
                    <span className="justify-self-end">
                      <ConfirmDelete label={`Delete overpayment of ${longDate(o.on)}`} onConfirm={() => void run(() => api.delete(`/mortgages/${account.id}/overpayments/${o.id}`))} />
                    </span>
                  </li>
                ))}
              </RowTable>
            )}
            <Button variant="ghost" className="mt-2 w-full" onClick={() => setDialog('overpayment')} disabled={!m.configured}>
              Add an overpayment
            </Button>
          </Card>
        </div>
      </div>

      <details className="rounded-tile bg-surface px-5 py-3 shadow-tile">
        <summary className="cursor-pointer text-sm font-semibold text-ink">Payment day, interest and import from a bank PDF</summary>
        <div className="mt-3 space-y-3">
          {m.configured && <SetupForm m={m} onSave={(payment_day, basis) => void run(() => api.put(`/mortgages/${account.id}`, { payment_day, basis }))} />}
          <PdfImport id={account.id} currency={c} onDone={() => { res.reload(); onChanged() }} />
        </div>
      </details>

      {dialog === 'rate' && (
        <Modal title="Add a rate change" onClose={() => setDialog(null)}>
          <MortgageTermForm currency={c} onAdd={async (body) => { const ok = await run(() => api.post(`/mortgages/${account.id}/terms`, body)); if (ok) setDialog(null); return ok }} />
        </Modal>
      )}
      {dialog === 'overpayment' && (
        <Modal title="Add an overpayment" onClose={() => setDialog(null)}>
          <OverpaymentForm currency={c} onAdd={async (body) => { const ok = await run(() => api.post(`/mortgages/${account.id}/overpayments`, body)); if (ok) setDialog(null); return ok }} />
        </Modal>
      )}
    </div>
  )
}
