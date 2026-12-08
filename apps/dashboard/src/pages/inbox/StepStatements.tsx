import clsx from 'clsx'
import { useState } from 'react'
import { CreateAccountSheet } from '../../components/imports/CreateAccountSheet'
import { UndoImport } from '../../components/imports/UndoImport'
import { isDemo } from '../../demo/mode'
import { accountTypeName } from '../../lib/labels'
import { useHousehold } from '../../lib/household'
import { Badge, Button, Card, ErrorText, Select } from '../../components/ui'
import { dayMonth } from '../../lib/dates'
import { formatMinor } from '../../lib/money'
import type { CloseStatus } from '../../lib/household'
import type { InboxFile, InboxTarget } from '../../types'
import { useApi } from '../../lib/useApi'
import type { Account } from '../../types'
import { BalanceCsv } from './BalanceCsv'
import { TransactionCsv } from './TransactionCsv'
import { DropZone } from './DropZone'
import { addedByTarget, adds, importLabel, plural, readyByDefault, totals, type Statements } from './useStatements'

const FileIcon = () => (
  <svg aria-hidden="true" viewBox="0 0 20 20" className="mt-0.5 size-5 shrink-0 text-muted" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
    <path d="M5 2.5h6.5L15.5 6.5v11h-10.5z" />
    <path d="M11.5 2.5v4h4" />
  </svg>
)

const period = (t: InboxTarget) => {
  const s = t.summary
  if (s.period_start && s.period_end) {
    const a = dayMonth(s.period_start)
    const b = dayMonth(s.period_end)
    return a.split(' ')[1] === b.split(' ')[1] ? `${a.split(' ')[0]} to ${b}` : `${a} to ${b}`
  }
  return s.detail ?? ''
}
export const sourceLine = (t: InboxTarget, file: string) => [t.kind, period(t)].filter(Boolean).join(', ') + `. ${file}`

export function endsLine(t: InboxTarget): { text: string; ok: boolean | null } | null {
  const s = t.summary
  if (s.end_minor === undefined || s.end_minor === null || !s.currency) return null
  const base = `Ends at ${formatMinor(s.end_minor, s.currency)}`
  if (s.matches === true) return { text: `${base}, matches the statement`, ok: true }
  if (s.matches === false) return { text: `${base}, does not match the statement`, ok: false }
  return { text: base, ok: null }
}

// Accounts whose statement is due and not among the files: "Still missing: Sam Current."
export function stillMissing(status: CloseStatus | null, files: InboxFile[]): string[] {
  if (!status) return []
  const covered = new Set(files.flatMap((f) => f.targets.map((t) => t.account_id)).filter((id): id is number => id !== null))
  return status.accounts.filter((a) => a.needs_statement && !a.has_statement && !covered.has(a.account_id)).map((a) => a.name)
}

const proposalLine = (p: NonNullable<InboxTarget['proposal']>) => `New account: ${p.name} · ${p.currency} · ${accountTypeName(p.type)}`

// Pick any account for a file that matched none. With a proposal ("It’s one I have") the bank's own
// accounts come first, and the account Njord suggests is already chosen: Use it, or pick another.
function AccountChoice({ t, file, onAssign }: { t: InboxTarget; file: string; onAssign: (t: InboxTarget, id: number) => void }) {
  const proposal = t.proposal ?? null
  const suggested = t.suggested_account_id ?? null
  const [value, setValue] = useState(suggested === null ? '' : String(suggested))
  const option = (c: InboxTarget['choices'][number]) => (
    <option key={c.id} value={c.id}>
      {c.name}
    </option>
  )
  const bank = proposal ? t.choices.filter((c) => c.institution === proposal.institution) : []
  const others = proposal ? t.choices.filter((c) => c.institution !== proposal.institution) : t.choices
  const chosen = t.choices.find((c) => String(c.id) === value)
  return (
    <>
      <Select
        aria-label={proposal ? `It’s one I have (${file})` : `Account for ${file}`}
        className="w-full medium:w-56"
        value={value}
        onChange={(e) => {
          setValue(e.target.value)
          if (e.target.value) onAssign(t, Number(e.target.value))
        }}
      >
        <option value="">{proposal ? 'It’s one I have' : 'Choose the account…'}</option>
        {bank.length > 0 && <optgroup label={proposal?.institution}>{bank.map(option)}</optgroup>}
        {proposal && others.length > 0 ? <optgroup label={bank.length > 0 ? 'Other banks' : 'Accounts'}>{others.map(option)}</optgroup> : others.map(option)}
      </Select>
      {chosen && suggested !== null && value === String(suggested) && (
        <Button variant="ghost" onClick={() => onAssign(t, chosen.id)}>
          Use {chosen.name}
        </Button>
      )}
    </>
  )
}

// A file that matched no account, with Njord's proposal: make the account from the file, or say it
// is one that already exists. The demo only shows the proposal.
function NewAccount({ t, file, onAssign, onCreated }: { t: InboxTarget; file: string; onAssign: (t: InboxTarget, id: number) => void; onCreated: () => void }) {
  const { members } = useHousehold()
  const [open, setOpen] = useState(false)
  if (!t.proposal || isDemo()) return null
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <Button variant="ghost" onClick={() => setOpen(true)}>
        Create this account
      </Button>
      <AccountChoice t={t} file={file} onAssign={onAssign} />
      {open && (
        <CreateAccountSheet
          proposal={t.proposal}
          members={members}
          fileName={file}
          onClose={() => setOpen(false)}
          onCreated={(account) => {
            setOpen(false)
            onCreated()
            onAssign(t, account.id)
          }}
        />
      )}
    </div>
  )
}

// Step 1: add the month's statements. Njord works out which account each file is.
export function StepAdd({ s, status, compact, onImported }: { s: Statements; status: CloseStatus | null; compact?: boolean; onImported?: () => void }) {
  const files = s.preview?.files ?? []
  const accounts = useApi<Account[]>('/accounts')
  const open = (Array.isArray(accounts.data) ? accounts.data : []).filter((a) => a.status === 'active')
  const missing = stillMissing(status, files)
  return (
    <div className="space-y-4">
      <DropZone onFiles={s.add} busy={s.busy} compact={compact} />
      {s.error && <ErrorText>{s.error}</ErrorText>}
      {files.length > 0 && (
        <Card title="Files added" subtitle={plural(files.length, 'file')}>
          <ul className="divide-y divide-line">
            {files.map((f) => (
              <li key={f.name} className="flex flex-wrap items-start gap-3 py-3">
                <FileIcon />
                <div className="min-w-0 flex-1">
                  {f.error ? (
                    <>
                      <p className="text-sm font-semibold text-ink">{f.name}</p>
                      <ErrorText>{f.error}</ErrorText>
                    </>
                  ) : (
                    f.targets.map((t) => (
                      <div key={t.key} className="mb-1">
                        <p className="text-sm font-semibold text-ink">{t.account_id === null && t.proposal ? proposalLine(t.proposal) : (t.account_name ?? 'Which account is this?')}</p>
                        <p className="text-small text-muted">{sourceLine(t, f.name)}</p>
                        {t.account_id === null &&
                          (t.proposal ? (
                            <NewAccount t={t} file={f.name} onAssign={s.assignTo} onCreated={accounts.reload} />
                          ) : (
                            <div className="mt-2">
                              <AccountChoice t={t} file={f.name} onAssign={s.assignTo} />
                            </div>
                          ))}
                      </div>
                    ))
                  )}
                </div>
                <Button variant="ghost" className="px-2.5 py-1" aria-label={`Remove ${f.name}`} onClick={() => s.remove(f.name)}>
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {missing.length > 0 && (
        <p className="text-sm text-muted">
          Not here yet: <strong className="font-semibold text-ink">{missing.join(', ')}</strong>. Add {missing.length === 1 ? 'its statement' : 'their statements'}, or type {missing.length === 1 ? 'its balance' : 'their balances'} in step 3.
        </p>
      )}
      <details className="rounded-tile bg-surface px-5 py-3 shadow-tile">
        <summary className="cursor-pointer text-sm font-semibold text-ink">Transactions for one account from a file Njord does not recognise</summary>
        <div className="mt-3">
          <TransactionCsv accounts={open} onDone={() => onImported?.()} />
        </div>
      </details>
      <details className="rounded-tile bg-surface px-5 py-3 shadow-tile">
        <summary className="cursor-pointer text-sm font-semibold text-ink">Balances for several accounts from a spreadsheet</summary>
        <div className="mt-3">
          <BalanceCsv />
        </div>
      </details>
    </div>
  )
}

// Step 2: what each file would add; nothing is written until Import.
export function StepCheck({ s, status, undone, onUndone, onImported }: { s: Statements; status: CloseStatus | null; undone: number[]; onUndone: (batchId: number) => void; onImported?: () => void }) {
  const files = s.committed?.files ?? s.preview?.files ?? []
  const found = totals(s.preview?.files ?? [])
  const chosen = totals(s.pickedFiles)
  const missing = stillMissing(status, s.preview?.files ?? [])
  const done = s.committed !== null
  const wasUndone = (t: InboxTarget) => typeof t.result?.batch_id === 'number' && undone.includes(t.result.batch_id)
  const [asking, setAsking] = useState<{ t: InboxTarget; file: string } | null>(null)
  return (
    <div className="space-y-4">
      <Card title={done ? 'What was imported' : 'Check what is new'} subtitle={s.preview ? `${plural(s.preview.files.length, 'file')}, ${importLabel(found)} found` : undefined}>
        {files.length === 0 ? (
          <p className="text-sm text-muted">Add the month’s statements in step 1 first.</p>
        ) : (
          <ul className="divide-y divide-line">
            {files.map((f) =>
              f.error ? (
                <li key={f.name} className="flex gap-3 py-3">
                  <FileIcon />
                  <div>
                    <p className="text-sm font-semibold text-ink">{f.name}</p>
                    <ErrorText>{f.error}</ErrorText>
                  </div>
                </li>
              ) : (
                f.targets.map((t, i) => {
                  const ends = endsLine(t)
                  const a = adds(t)
                  const ready = readyByDefault(f)
                  return (
                    <li key={t.key} className="grid grid-cols-[auto_1fr] items-start gap-x-3 gap-y-1 py-3 medium:grid-cols-[auto_1fr_10rem_auto]">
                      <FileIcon />
                      <div className="min-w-0">
                        <p className="text-sm font-semibold text-ink">{t.account_id === null && t.proposal ? proposalLine(t.proposal) : (t.account_name ?? 'Which account is this?')}</p>
                        <p className="text-small text-muted">{sourceLine(t, f.name)}</p>
                        {ends && <p className={clsx('text-small', ends.ok === true ? 'text-ok' : ends.ok === false ? 'text-warn' : 'text-muted')}>{ends.text}</p>}
                        {(t.summary.warnings ?? []).map((w) => (
                          <p key={w} role="status" className="text-small text-warn">
                            {w}
                          </p>
                        ))}
                        {t.error && <ErrorText>{t.error}</ErrorText>}
                      </div>
                      <p className="col-start-2 text-sm font-semibold text-ink medium:col-start-auto">
                        {done ? (
                          t.result?.status === 'imported' ? (wasUndone(t) ? 'Import undone' : `${t.result.added} added`) : t.result?.status === 'nothing new' ? 'Nothing new' : t.result ? `${t.result.status}: ${t.result.message}` : 'Not imported'
                        ) : t.account_id === null ? (
                          ''
                        ) : (t.summary.new ?? 0) === 0 && (t.summary.duplicate ?? 0) > 0 ? (
                          'Nothing new: already in'
                        ) : (
                          [a.transactions ? `${a.transactions} new` : null, a.balances ? plural(a.balances, 'balance') : null, t.summary.duplicate ? `${t.summary.duplicate} already in` : null].filter(Boolean).join(', ') || '0 new'
                        )}
                      </p>
                      <div className="col-start-2 flex items-center gap-2 medium:col-start-auto medium:justify-end">
                        {!done && t.account_id === null && (t.proposal ? <NewAccount t={t} file={f.name} onAssign={s.assignTo} onCreated={() => {}} /> : <AccountChoice t={t} file={f.name} onAssign={s.assignTo} />)}
                        {!done && t.account_id !== null && i === 0 && (
                          <>
                            {ready && s.picked.includes(f.name) && <Badge tone="ok">Ready</Badge>}
                            <label className="inline-flex items-center gap-1.5 text-small text-muted">
                              <input type="checkbox" aria-label={`Import ${f.name}`} checked={s.picked.includes(f.name)} onChange={(e) => s.pick(f.name, e.target.checked)} />
                              Import
                            </label>
                          </>
                        )}
                        {done && t.result?.status === 'imported' && (wasUndone(t) ? <Badge>Undone</Badge> : <Badge tone="ok">Imported</Badge>)}
                        {done && t.result?.status === 'imported' && !wasUndone(t) && typeof t.result.batch_id === 'number' && !isDemo() && (
                          <Button variant="ghost" className="px-2.5 py-1" aria-label={`Undo ${f.name}`} onClick={() => setAsking({ t, file: f.name })}>
                            Undo
                          </Button>
                        )}
                      </div>
                    </li>
                  )
                })
              ),
            )}
          </ul>
        )}
        {!done && s.preview && <p className="mt-2 text-small text-muted">Files that add nothing new, look like a copy of what is already there, or need an account are not ticked.</p>}
      </Card>
      {missing.length > 0 && (
        <p className="flex flex-wrap items-center gap-2 rounded-control bg-warn/10 px-4 py-2.5 text-sm text-ink">
          <strong className="font-semibold text-warn">Still missing:</strong> {missing.join(', ')}. Add {missing.length === 1 ? 'its statement' : 'their statements'} or type {missing.length === 1 ? 'its balance' : 'their balances'} in the next step.
        </p>
      )}
      {s.error && <ErrorText>{s.error}</ErrorText>}
      {asking && typeof asking.t.result?.batch_id === 'number' && (
        <UndoImport
          batchId={asking.t.result.batch_id}
          {...addedByTarget(asking.t)}
          fileName={asking.file}
          detail={[asking.t.kind, period(asking.t), asking.t.account_name].filter(Boolean).join(' · ')}
          onCancel={() => setAsking(null)}
          onDone={() => {
            onUndone(asking.t.result?.batch_id as number)
            setAsking(null)
          }}
          onAlreadyUndone={() => {
            // Undone from somewhere else (or before a reload): it is gone, so show it so.
            onUndone(asking.t.result?.batch_id as number)
            setAsking(null)
          }}
        />
      )}
      {!done && s.preview && (
        <div className="flex justify-end">
          <Button
            disabled={s.pickedFiles.length === 0 || s.busy}
            onClick={async () => {
              const r = await s.commit()
              if (r) onImported?.()
            }}
          >
            {`Import ${importLabel(chosen)}`}
          </Button>
        </div>
      )}
    </div>
  )
}
