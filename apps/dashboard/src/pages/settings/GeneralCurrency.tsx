import { useState } from 'react'
import { api, errorText } from '../../api/client'
import { RouterLink } from '../../components/shell/RouterLink'
import { Button, Card, ErrorText, Select, SkeletonRows } from '../../components/ui'
import { longDate } from '../../lib/dates'
import { useHousehold } from '../../lib/household'
import { CURRENCIES } from '../../lib/money'
import { useApi } from '../../lib/useApi'

interface CurrencyState {
  currency: string
  missing: { currency: string; needed_from: string; rates_from: string | null }[]
}

// The general currency every total is shown in. Changing it rewrites nothing: figures are converted
// at the rate of their own date, so Njord lists the past rates the new currency needs and fetches
// them only when asked (only currency pairs and dates leave this computer).
export function GeneralCurrency() {
  const { reloadMeta } = useHousehold()
  const res = useApi<CurrencyState>('/settings/currency')
  const [state, setState] = useState<CurrencyState | null>(null)
  const [chosen, setChosen] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const shown = state ?? (res.data && Array.isArray(res.data.missing) ? res.data : null)
  const current = shown?.currency
  const picked = chosen ?? current ?? 'GBP'

  async function act<T>(run: () => Promise<T>, after: (result: T) => void) {
    setBusy(true)
    setError(null)
    setNote(null)
    try {
      after(await run())
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="General currency">
      {!shown ? (
        <SkeletonRows rows={2} />
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-muted">Every total is shown in {current}. Accounts in other currencies are converted at the rate of their own date.</p>
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="General currency"
              value={picked}
              onChange={(e) => {
                setChosen(e.target.value)
                setConfirming(false)
              }}
              className="w-28"
            >
              {CURRENCIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </Select>
            <Button variant="ghost" disabled={picked === current || busy} onClick={() => setConfirming(true)}>
              Change the general currency
            </Button>
          </div>
          {confirming && (
            <div role="group" aria-label={`Change to ${picked}`} className="rounded-control bg-surface-2 p-4 text-sm">
              <p className="font-semibold text-ink">Show every total in {picked}?</p>
              <p className="mt-1 text-muted">Figures are converted at the rate of their own date. Nothing you have stored changes, and you can change back at any time. Past months need rates into {picked}; Njord says which and can fetch them.</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button
                  disabled={busy}
                  onClick={() =>
                    void act(
                      () => api.put<CurrencyState>('/settings/currency', { currency: picked }),
                      (next) => {
                        setState(next)
                        setChosen(null)
                        setConfirming(false)
                        reloadMeta()
                      },
                    )
                  }
                >
                  Change to {picked}
                </Button>
                <Button variant="ghost" onClick={() => setConfirming(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          )}
          {shown.missing.length > 0 && (
            <div className="rounded-control border border-line p-4 text-sm">
              <p className="font-semibold text-ink">Past rates into {current} are missing</p>
              <ul className="mt-1 list-disc pl-5 text-muted">
                {shown.missing.map((m) => (
                  <li key={m.currency}>
                    {m.currency}, needed from {longDate(m.needed_from)}
                    {m.rates_from ? ` (rates start on ${longDate(m.rates_from)})` : ''}
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-small text-muted">
                Until they are there, those months show a missing rate. Fetch them from Frankfurter (it receives only currency pairs and dates), or type them in{' '}
                <RouterLink href="/settings/rates" className="font-semibold text-ink underline underline-offset-2">
                  Exchange rates
                </RouterLink>
                .
              </p>
              <Button
                className="mt-3"
                disabled={busy}
                onClick={() =>
                  void act(
                    () => api.post<{ added: number; errors: string[] }>('/fx-rates/fetch'),
                    (r) => {
                      setNote(`${r.added} ${r.added === 1 ? 'rate' : 'rates'} fetched.`)
                      if (r.errors.length) setError(r.errors.join(' '))
                      void api.get<CurrencyState>('/settings/currency').then(setState).catch(() => undefined)
                    },
                  )
                }
              >
                {busy ? 'Fetching…' : 'Fetch the history'}
              </Button>
            </div>
          )}
          {error && <ErrorText>{error}</ErrorText>}
          {note && (
            <p role="status" className="text-small font-semibold text-ok">
              {note}
            </p>
          )}
        </div>
      )}
    </Card>
  )
}
