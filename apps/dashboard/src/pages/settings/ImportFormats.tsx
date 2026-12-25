import { useState } from 'react'
import { api, errorText } from '../../api/client'
import { Button, Card, ErrorText } from '../../components/ui'
import { isDemo, NOTHING_SAVED } from '../../demo/mode'
import { dayMonthLong } from '../../lib/dates'
import { useApi } from '../../lib/useApi'
import type { LearnedFormat } from '../../types'

const BUILT_IN = 'Barclays PDFs and CSVs, Revolut PDFs and Yonder CSVs are read without anything here, so they are not listed.'

const added = (iso: string) => `${dayMonthLong(iso)} ${iso.slice(0, 4)}`
const joined = (names: string[]) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`)

function usedFor({ files, accounts }: LearnedFormat['used']): string {
  if (files === 0) return 'Not used yet'
  return `Used for ${files} ${files === 1 ? 'file' : 'files'}${accounts.length > 0 ? `, into ${joined(accounts)}` : ''}`
}

function Intro() {
  return <p className="text-sm text-muted">How Njord reads each bank’s CSV, from the columns you showed it.</p>
}

function BuiltIn() {
  return (
    <p className="mt-4 flex items-start gap-2 rounded-control bg-surface-2 px-3 py-2.5 text-small text-muted">
      <svg aria-hidden="true" viewBox="0 0 20 20" className="mt-0.5 size-3.5 shrink-0 text-ok" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M4 10.5l4 4 8-9" />
      </svg>
      {BUILT_IN}
    </p>
  )
}

function Row({ format, onDeleted }: { format: LearnedFormat; onDeleted: () => void }) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function remove() {
    setBusy(true)
    setError(null)
    try {
      await api.delete(`/imports/formats/${format.id}`)
      onDeleted()
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }
  return (
    <li className="py-4 first:pt-1">
      <div className="flex items-start gap-3">
        <span aria-hidden="true" className="flex size-9 shrink-0 items-center justify-center rounded-control bg-surface-2 text-sm font-semibold text-ink">
          {format.bank.slice(0, 1).toUpperCase()}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm text-ink">
            <span className="font-semibold">{format.bank}</span> <span className="text-muted">· {format.header.length} columns · added {added(format.created_at)}</span>
          </p>
          <p className="mt-0.5 text-small text-muted">{usedFor(format.used)}</p>
          <p className="mt-2 hidden flex-wrap gap-1.5 medium:flex">
            <span className="sr-only">Columns:</span>
            {format.header.map((h, i) => (
              <span key={i} className="rounded-mark bg-surface-2 px-1.5 py-0.5 font-mono text-label text-ink">
                {h}
              </span>
            ))}
          </p>
        </div>
        {!asking && (
          <Button variant="ghost" aria-label={`Delete how Njord reads ${format.bank}’s CSV`} onClick={() => setAsking(true)}>
            Delete
          </Button>
        )}
      </div>
      {asking && (
        <div className="mt-3 rounded-control bg-danger/10 p-4 medium:ml-12">
          <p className="text-sm font-semibold text-ink">Delete how Njord reads {format.bank}’s CSV?</p>
          <p className="mt-1 text-sm text-ink">Payments already imported stay. The next {format.bank} file with these columns asks for its columns again.</p>
          {error && (
            <div className="mt-2">
              <ErrorText>{error}</ErrorText>
            </div>
          )}
          <div className="mt-3 flex gap-2">
            <Button variant="danger-strong" disabled={busy} onClick={() => void remove()}>
              Delete
            </Button>
            <Button variant="ghost" disabled={busy} onClick={() => setAsking(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </li>
  )
}

// Settings > Import formats: the banks whose CSV Njord has learned, as they showed it the columns.
export function ImportFormats() {
  if (isDemo()) return <DemoFormats />
  return <Learned />
}

function Learned() {
  const formats = useApi<LearnedFormat[]>('/imports/formats')
  return (
    <div className="space-y-4">
      <Intro />
      <Card title="Banks whose CSV Njord has learned">
        <p className="-mt-1 mb-3 text-small text-muted">Deleting one never removes payments. The next file from that bank asks for its columns again.</p>
        {formats.error && !formats.data && <ErrorText>{formats.error}</ErrorText>}
        {formats.data && formats.data.length === 0 && <p className="text-sm text-muted">None yet. When you show Njord the columns of a bank’s CSV, it remembers them here.</p>}
        {formats.data && formats.data.length > 0 && (
          <ul className="divide-y divide-line">
            {formats.data.map((f) => (
              <Row key={f.id} format={f} onDeleted={formats.reload} />
            ))}
          </ul>
        )}
        <BuiltIn />
      </Card>
    </div>
  )
}

// The demo keeps nothing and learns nothing: it only says how this works.
function DemoFormats() {
  return (
    <div className="space-y-4">
      <Intro />
      <Card title="Banks whose CSV Njord has learned">
        <p className="text-sm text-ink">Show Njord the columns of any bank’s CSV in the Inbox, once, and it remembers them here. The next file from that bank goes straight through.</p>
        <p className="mt-2 text-small text-muted">{NOTHING_SAVED}</p>
        <BuiltIn />
      </Card>
    </div>
  )
}
