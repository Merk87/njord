import { useState, type ChangeEvent } from 'react'
import { api, ApiError } from '../../api/client'
import { Badge, Button, Card, ErrorText, Label } from '../../components/ui'
import { longDate } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import type { ImportPreview } from '../../types'

const TONE = { new: 'ok', unchanged: 'neutral', conflict: 'danger', error: 'danger' } as const

// Balances for many accounts at once, from a spreadsheet (moved from the old Imports page).
export function BalanceCsv() {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const fail = (e: unknown) => setError(e instanceof ApiError ? e.message : 'Could not reach the server')

  async function choose(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0] ?? null
    setFile(chosen)
    setPreview(null)
    setResult(null)
    setError(null)
    if (!chosen) return
    setBusy(true)
    try {
      setPreview(await api.upload<ImportPreview>('/imports/snapshots/preview', chosen))
    } catch (e) {
      fail(e)
    } finally {
      setBusy(false)
    }
  }

  async function commit() {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const done = await api.upload<{ batch_id: number; row_count: number }>('/imports/snapshots/commit', file)
      setResult(`Imported ${done.row_count} rows.`)
      setPreview(null)
    } catch (e) {
      fail(e)
    } finally {
      setBusy(false)
    }
  }

  const fresh = preview?.rows.filter((r) => r.status === 'new').length ?? 0

  return (
    <div className="space-y-4">
      <Card title="Balances from a spreadsheet">
        <div className="space-y-3">
          <Label text="CSV file">
            <input type="file" accept=".csv,text/csv" onChange={choose} className="block text-sm text-ink" />
          </Label>
          <p className="text-xs text-muted">
            Columns: <code>account</code>, <code>as_of</code> (YYYY-MM-DD or DD/MM/YYYY), <code>amount</code>, optional <code>currency</code>. Quote amounts that contain commas, for example "£1,234.50".
            Nothing is saved until you press Import.
          </p>
          {error && <ErrorText>{error}</ErrorText>}
          {result && <p role="status" className="text-sm text-ok">{result}</p>}
        </div>
      </Card>

      {preview && (
        <Card title="Preview">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm tabular-nums">
              <thead>
                <tr className="text-muted">
                  {['Line', 'Account', 'Date', 'Amount', 'Status', 'Note'].map((h) => (
                    <th key={h} scope="col" className="py-1.5 font-medium">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={r.line} className="border-t border-line">
                    <td className="py-1.5 pr-3 text-muted">{r.line}</td>
                    <td className="py-1.5 pr-3">{r.account_name || '–'}</td>
                    <td className="py-1.5 pr-3">{r.as_of ? longDate(r.as_of) : '–'}</td>
                    <td className="py-1.5 pr-3">{r.amount_minor !== null && r.currency ? formatMinor(r.amount_minor, r.currency) : '–'}</td>
                    <td className="py-1.5 pr-3"><Badge tone={TONE[r.status]}>{r.status}</Badge></td>
                    <td className="py-1.5 text-muted">{r.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex items-center gap-3">
            <Button onClick={commit} disabled={!preview.can_commit || busy}>
              {`Import ${fresh} new ${fresh === 1 ? 'row' : 'rows'}`}
            </Button>
            {!preview.can_commit && <p className="text-sm text-danger">Fix the highlighted rows in your file and upload it again.</p>}
          </div>
        </Card>
      )}
    </div>
  )
}
