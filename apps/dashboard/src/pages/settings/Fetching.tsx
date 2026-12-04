import { useState } from 'react'
import { api, errorText } from '../../api/client'
import { Card, ErrorText, SegmentedControl, SkeletonRows } from '../../components/ui'
import { useApi } from '../../lib/useApi'

type Choice = 'ask' | 'auto'

// Whether Njord fetches exchange rates and share prices by itself. Off in the desktop app until
// someone chooses: share prices send the household's tickers to Yahoo.
export function Fetching() {
  const res = useApi<{ automatic: boolean }>('/settings/fetching')
  const [chosen, setChosen] = useState<boolean | null>(null)
  const [error, setError] = useState<string | null>(null)
  const automatic = chosen ?? (typeof res.data?.automatic === 'boolean' ? res.data.automatic : null)

  async function change(next: Choice) {
    setError(null)
    try {
      const r = await api.put<{ automatic: boolean }>('/settings/fetching', { automatic: next === 'auto' })
      setChosen(r.automatic)
    } catch (e) {
      setError(errorText(e))
    }
  }

  return (
    <Card title="Fetching rates and prices">
      {automatic === null ? (
        <SkeletonRows rows={1} />
      ) : (
        <SegmentedControl<Choice>
          label="Fetch rates and share prices"
          options={[
            { value: 'ask', label: 'Only when I ask' },
            { value: 'auto', label: 'Automatically' },
          ]}
          value={automatic ? 'auto' : 'ask'}
          onChange={(v) => void change(v)}
        />
      )}
      <p className="mt-3 text-small text-muted">
        Automatically, Njord fetches exchange rates (from Frankfurter) and share prices every few hours. Share prices send your tickers to Yahoo. Only when I ask, nothing is sent until you press Refresh prices in Markets or Fetch the history.
      </p>
      {error && <ErrorText>{error}</ErrorText>}
    </Card>
  )
}
