import { useState, type ChangeEvent } from 'react'
import { api, errorText } from '../../api/client'
import { Badge, Button, Card, ErrorText, Label, Select } from '../../components/ui'
import { longDate } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import { useHousehold } from '../../lib/household'
import type { Account, TxPreview } from '../../types'

// One file of transactions for one chosen account, for
// files the Inbox cannot place on its own.
const TONE = { new: 'ok', duplicate: 'neutral', error: 'danger' } as const

export function TransactionCsv({ accounts, onDone }: { accounts: Account[]; onDone: () => void }) {
  const [accountId, setAccountId] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<TxPreview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [fileAccount, setFileAccount] = useState('')
  const chosen = accountId || (accounts[0] ? String(accounts[0].id) : '')
  const { currency: general } = useHousehold()
  const accountCurrency = accounts.find((a) => String(a.id) === chosen)?.currency ?? general
  const fileParam = (fa: string) => (fa ? `&file_account=${encodeURIComponent(fa)}` : '')

  async function runPreview(f: File, account: string, fa = '') {
    setBusy(true)
    setError(null)
    setPreview(null)
    try {
      setPreview(await api.upload<TxPreview>(`/imports/transactions/preview?account_id=${account}${fileParam(fa)}`, f))
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  function pick(event: ChangeEvent<HTMLInputElement>) {
    const f = event.target.files?.[0] ?? null
    setFile(f)
    setResult(null)
    setFileAccount('')
    if (f && chosen) void runPreview(f, chosen)
  }

  async function commit() {
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const done = await api.upload<{ added: number }>(`/imports/transactions/commit?account_id=${chosen}${fileParam(fileAccount)}`, file)
      setResult(`Imported ${done.added} new ${done.added === 1 ? 'transaction' : 'transactions'}.`)
      setPreview(null)
      setFile(null)
      onDone()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="Import a bank file">
      <div className="grid gap-3 sm:grid-cols-2">
        <Label text="Import into account">
          <Select value={chosen} onChange={(e) => { setAccountId(e.target.value); setFileAccount(''); if (file) void runPreview(file, e.target.value) }}>
            {accounts.map((a) => <option key={a.id} value={a.id}>{`${a.name} (${a.institution})`}</option>)}
          </Select>
        </Label>
        <Label text="Yonder or Barclays CSV, or a Barclays statement PDF">
          <input type="file" accept=".csv,text/csv,.pdf,application/pdf" onChange={pick} className="block text-sm text-ink" />
        </Label>
      </div>
      <p className="mt-2 text-label text-muted">The file type is detected from its header. Pick the account the file belongs to; a file with several accounts can be uploaded once per account. Nothing is saved until you press Import, and importing the same rows again adds nothing.</p>
      {error && <ErrorText>{error}</ErrorText>}
      {result && <p role="status" className="mt-2 text-sm text-ok">{result}</p>}
      {preview?.needs_account_choice && (
        <div className="mt-3 max-w-md space-y-1">
          <Label text="This file holds several accounts. Which one belongs to the account above?">
            <Select
              value={fileAccount}
              onChange={(e) => { setFileAccount(e.target.value); if (file && e.target.value) void runPreview(file, chosen, e.target.value) }}
            >
              <option value="">Choose…</option>
              {preview.file_accounts.map((a) => <option key={a.value} value={a.value}>{`${a.value || '(blank)'} · ${a.count} rows`}</option>)}
            </Select>
          </Label>
          <p className="text-label text-muted">Upload the same file again for each of your other accounts and pick that account's number each time.</p>
        </div>
      )}
      {preview && !preview.needs_account_choice && (
        <div className="mt-3 space-y-2">
          <p className="text-sm text-ink">
            <Badge tone="info">{preview.profile}</Badge>{' '}
            {`${preview.counts.new} new, ${preview.counts.duplicate} already imported, ${preview.counts.error} with errors`}
          </p>
          {preview.warnings?.map((w) => <p key={w} role="alert" className="text-sm text-warn">{w}</p>)}
          {preview.balance_note && <p className="text-sm text-muted">{preview.balance_note}</p>}
          {preview.statement && (
            <p className="text-sm text-muted">
              {`Statement ${longDate(preview.statement.period_start)} to ${longDate(preview.statement.period_end)}: balance ${formatMinor(preview.statement.start_minor, accountCurrency)} at the start, ${formatMinor(preview.statement.end_minor, accountCurrency)} at the end. The end balance is recorded as the balance on ${longDate(preview.statement.period_end)}.`}
            </p>
          )}
          <div className="max-h-72 overflow-auto">
            <table className="w-full text-left text-sm tabular-nums">
              <thead><tr className="text-muted">{['Line', 'Date', 'Description', 'Amount', 'Status'].map((h) => <th key={h} scope="col" className="py-1 pr-3 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={r.line} className="border-t border-line">
                    <td className="py-1 pr-3 text-muted">{r.line}</td>
                    <td className="py-1 pr-3">{r.posted_on ? longDate(r.posted_on) : '–'}</td>
                    <td className="py-1 pr-3">{r.description || r.message}</td>
                    <td className="py-1 pr-3">{r.amount_minor !== null ? formatMinor(r.amount_minor, accountCurrency) : '–'}</td>
                    <td className="py-1 pr-3"><Badge tone={TONE[r.status]}>{r.status}</Badge>{r.message && r.description ? ` ${r.message}` : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Button onClick={() => void commit()} disabled={!preview.can_commit || busy}>{`Import ${preview.counts.new} new`}</Button>
          {!preview.can_commit && <p className="text-sm text-danger">Fix the rows with errors in your file and upload it again.</p>}
        </div>
      )}
    </Card>
  )
}
