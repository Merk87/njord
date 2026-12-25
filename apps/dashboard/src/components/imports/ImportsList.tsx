import clsx from 'clsx'
import { useState } from 'react'
import { isDemo } from '../../demo/mode'
import { dayMonth, dayMonthLong } from '../../lib/dates'
import { useApi } from '../../lib/useApi'
import type { ImportRecord } from '../../types'
import { Button, Card, ErrorText } from '../ui'
import { nameList, UndoImport, type Removed } from './UndoImport'

const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
const added = (r: { transactions: number; balances: number }) => [count(r.transactions, 'payment'), count(r.balances, 'balance')].join(', ')

// "8 December 2026, 11:20" for when it went in; "8 Dec, 11:42" for when it was undone.
const time = (iso: string) => iso.slice(11, 16)
const when = (iso: string) => `${dayMonthLong(iso)} ${iso.slice(0, 4)}, ${time(iso)}`
const whenShort = (iso: string) => `${dayMonth(iso.slice(0, 10))}, ${time(iso)}`

// "1 to 30 November": the period a file covered, in the words the Inbox uses.
function period(r: ImportRecord): string {
  if (!r.period_start || !r.period_end) return ''
  const a = dayMonthLong(r.period_start)
  const b = dayMonthLong(r.period_end)
  return a.split(' ')[1] === b.split(' ')[1] ? `${a.split(' ')[0]} to ${b}` : `${a} to ${b}`
}

// What each file added to an account, newest first. Undone imports stay, faded, with when. The demo
// shows the list and no Undo.
export function ImportsList({ accountId, accountName, onChanged }: { accountId: number; accountName: string; onChanged?: () => void }) {
  const imports = useApi<ImportRecord[]>(`/accounts/${accountId}/imports`)
  const [asking, setAsking] = useState<ImportRecord | null>(null)
  const [undone, setUndone] = useState<{ id: number; removed: Removed; format: boolean } | null>(null)
  const list = Array.isArray(imports.data) ? imports.data : []
  if (imports.error && list.length === 0) return isDemo() ? null : <ErrorText>{imports.error}</ErrorText>
  if (list.length === 0) return null
  const shown = undone && list.some((r) => r.batch_id === undone.id && r.undone_at) ? undone : null
  return (
    <Card title="Imports" subtitle="What each file added, newest first">
      {shown && (
        <p role="status" className="mb-3 rounded-control bg-surface-2 px-4 py-2.5 text-sm text-ink">
          <strong className="font-semibold">Import undone.</strong> {count(shown.removed.transactions, 'payment')} and {count(shown.removed.balances, 'balance')} removed. {shown.format ? 'Add the file again, or show Njord the columns again if they were wrong.' : 'Add the file again to import it.'}
        </p>
      )}
      <ul className="divide-y divide-line">
        {list.map((r) => (
          <li key={r.batch_id} className={clsx('flex flex-wrap items-center gap-3 py-3', r.undone_at && 'opacity-60')}>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-ink">{period(r) || r.kind}</p>
              <p className="break-words text-small text-muted">{[r.file_name, r.kind].filter(Boolean).join(' · ')}</p>
              {r.accounts.length > 1 && <p className="text-small text-muted">{`Balances for ${nameList(r.accounts)}`}</p>}
              <p className="text-small text-muted">{when(r.created_at)}</p>
              <p className="text-small text-muted">{r.undone_at ? `Removed: ${added(r)}` : added(r)}</p>
            </div>
            {r.undone_at ? (
              <p className="text-small font-semibold text-muted">Undone {whenShort(r.undone_at)}</p>
            ) : (
              !isDemo() && (
                <Button variant="ghost" aria-label={`Undo import of ${period(r) || when(r.created_at)}`} onClick={() => setAsking(r)}>
                  Undo
                </Button>
              )
            )}
          </li>
        ))}
      </ul>
      {asking && (
        <UndoImport
          batchId={asking.batch_id}
          transactions={asking.transactions}
          balances={asking.balances}
          fileName={asking.file_name ?? undefined}
          accounts={asking.accounts}
          format={asking.format ?? false}
          detail={[asking.kind, period(asking), accountName].filter(Boolean).join(' · ')}
          onCancel={() => {
            setAsking(null)
            imports.reload() // a 409 means it was undone elsewhere: show it so
          }}
          onDone={(removed) => {
            setUndone({ id: asking.batch_id, removed, format: asking.format ?? false })
            setAsking(null)
            imports.reload()
            onChanged?.()
          }}
        />
      )}
    </Card>
  )
}
