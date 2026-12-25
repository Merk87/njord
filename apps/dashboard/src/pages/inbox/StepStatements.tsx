import clsx from 'clsx'
import { useState } from 'react'
import { AccountChoice, NewAccount, NotThisAccount, Unread, WhoseStatement } from '../../components/imports/CardQuestions'
import { FileCardList } from '../../components/imports/FileCardList'
import { asksWhose, cardsOf, endsLine, leftOutLine, partLine, partName, partOf, period, proposalLine, sourceLine, tally, WHOSE_LINE, WHOSE_TITLE } from '../../components/imports/fileCards'
import { UndoImport } from '../../components/imports/UndoImport'
import { isDemo } from '../../demo/mode'
import { Badge, Button, Card, ErrorText, ROW, RowTable } from '../../components/ui'
import type { CloseStatus } from '../../lib/household'
import type { InboxFile, InboxTarget } from '../../types'
import { useApi } from '../../lib/useApi'
import type { Account } from '../../types'
import { BalanceCsv } from './BalanceCsv'
import { TransactionCsv } from './TransactionCsv'
import { DropZone } from './DropZone'
import { addedByTarget, adds, importLabel, isUnread, plural, readyByDefault, totals, type Statements } from './useStatements'

const FileIcon = () => (
  <svg aria-hidden="true" viewBox="0 0 20 20" className="mt-0.5 size-5 shrink-0 text-muted" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
    <path d="M5 2.5h6.5L15.5 6.5v11h-10.5z" />
    <path d="M11.5 2.5v4h4" />
  </svg>
)

// Each file's accounts: icon, what it is (the rest), what it adds, then the account question or
// Import. A wide box has them on one line; otherwise what it adds and the actions sit under the
// name. The last track grows with its widest row up to 16rem, the width of the account picker.
const TARGET_COLUMNS = 'grid-cols-[auto_minmax(0,1fr)] @2xl:grid-cols-[auto_minmax(0,1fr)_10rem_fit-content(16rem)]'

// Accounts whose statement is due and not among the files: "Still missing: Sam Current."
export function stillMissing(status: CloseStatus | null, files: InboxFile[]): string[] {
  if (!status) return []
  const covered = new Set(files.flatMap((f) => f.targets.map((t) => t.account_id)).filter((id): id is number => id !== null))
  return status.accounts.filter((a) => a.needs_statement && !a.has_statement && !covered.has(a.account_id)).map((a) => a.name)
}

// Step 1: add the month's statements. Njord works out which account each file is.
export function StepAdd({ s, status, compact, onImported }: { s: Statements; status: CloseStatus | null; compact?: boolean; onImported?: () => void }) {
  const files = s.preview?.files ?? []
  const accounts = useApi<Account[]>('/accounts')
  const open = (Array.isArray(accounts.data) ? accounts.data : []).filter((a) => a.status === 'active')
  const missing = stillMissing(status, files)
  return (
    <div className="space-y-4">
      <DropZone onFiles={s.add} busy={s.busy} disabled={s.importing} compact={compact} />
      {s.error && <ErrorText>{s.error}</ErrorText>}
      {files.length > 0 && (
        <section aria-labelledby="files-added">
          <h2 id="files-added" className="mb-2 text-heading font-semibold text-ink">
            Files added<span className="ml-2 text-small font-normal text-muted">{plural(files.length, 'file')}</span>
          </h2>
          <fieldset disabled={s.importing} className="min-w-0">
            <FileCardList
              cards={cardsOf(files, s.picked, s.undone, s.unread)}
              reading={s.busy ? s.files.filter((f) => !files.some((p) => p.name === f.name)).map((f) => f.name) : []}
              files={s.files}
              variant="inbox"
              actions={{ assign: s.assignTo, remove: s.remove, pick: s.pick, chooseBank: s.chooseBank, reread: s.reread, keep: s.keepShown, created: accounts.reload }}
              waiting={{ unread: s.unread, busy: s.busy }}
            />
          </fieldset>
        </section>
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
  const files = s.preview?.files ?? []
  // Parts without an outcome can still be answered, and their file ticked.
  const open = files.filter((f) => !f.targets.length || f.targets.some((t) => !t.result))
  const found = totals(files)
  const chosen = totals(s.pickedFiles)
  const missing = stillMissing(status, s.preview?.files ?? [])
  // An import was run and nothing added since is waiting to be answered or imported.
  const done = s.committed !== null && s.pickedFiles.length === 0 && tally(cardsOf(files, s.picked, s.undone, s.unread)).needYou === 0
  const wasUndone = (t: InboxTarget) => typeof t.result?.batch_id === 'number' && undone.includes(t.result.batch_id)
  const [asking, setAsking] = useState<{ t: InboxTarget; file: string } | null>(null)
  return (
    <div className="space-y-4">
      <Card title={done ? 'What was imported' : 'Check what is new'} subtitle={s.preview ? `${plural(s.preview.files.length, 'file')}, ${importLabel(found)} found` : undefined}>
        {files.length === 0 ? (
          <p className="text-sm text-muted">Add the month’s statements in step 1 first.</p>
        ) : (
          <fieldset disabled={s.importing} className="min-w-0">
            <RowTable columns={TARGET_COLUMNS} className="divide-y divide-line">
              {files.map((f) =>
                f.error ? (
                  <li key={f.name} className={`${ROW} items-start py-3`}>
                    <FileIcon />
                    <div className="col-[2/-1] min-w-0">
                      <p className="text-sm font-semibold text-ink">{f.name}</p>
                      <ErrorText>{f.error}</ErrorText>
                    </div>
                  </li>
                ) : (
                  f.targets.map((t, i) => {
                    // Once a part has been through an import, its row says what became of it.
                    const done = !!t.result
                    const firstOpen = f.targets.findIndex((x) => !x.result) === i
                    const unread = !done && s.unread[t.key] !== undefined
                    const ends = endsLine(t)
                    const part = partOf(f, t)
                    const named = partName(f, t)
                    // What happens to its balances: a quiet line, never a reason to untick the file.
                    const note = done ? (t.result?.status === 'imported' ? t.result.balance_note : null) : t.summary.balance_note
                    const a = adds(t)
                    const ready = readyByDefault(f)
                    const whose = !done && !unread && asksWhose(t)
                    // While any part asks whose it is, the file cannot be ticked.
                    const waits = f.targets.some(asksWhose) || isUnread(f, s.unread)
                    const title = asksWhose(t) ? WHOSE_TITLE : t.account_id === null && t.error ? f.name : t.account_id === null && t.proposal ? proposalLine(t.proposal) : (t.account_name ?? 'Which account is this?')
                    return (
                      <li key={t.key} className={`${ROW} items-start gap-y-1 py-3`}>
                        <FileIcon />
                        <div className="min-w-0">
                          <p className="text-sm font-semibold text-ink">{title}</p>
                          {part && <p className="text-small font-semibold text-ink wrap-anywhere">{partLine(part)}</p>}
                          <p className="text-small text-muted">{sourceLine(t, f.name)}</p>
                          {ends && <p className={clsx('text-small', ends.ok === true ? 'text-ok' : ends.ok === false ? 'text-warn' : 'text-muted')}>{ends.text}</p>}
                          {(t.summary.warnings ?? []).map((w) => (
                            <p key={w} role="status" className="text-small text-warn">
                              {w}
                            </p>
                          ))}
                          {note && <p className="text-small text-muted">{note}</p>}
                          {whose && <p className="text-small text-muted">{WHOSE_LINE}</p>}
                          {t.error && <ErrorText>{t.error}</ErrorText>}
                          {unread && <Unread t={t} chosen={s.unread[t.key]} busy={s.busy} onRetry={s.reread} onKeep={() => s.keepShown(t.key)} />}
                          {!done && !unread && !isDemo() && t.matched_by === 'balance' && t.account_id !== null && !t.error && t.summary.can_commit && (t.summary.new ?? 0) > 0 && (
                            <NotThisAccount t={t} file={named} onAssign={s.assignTo} onCreated={() => {}} />
                          )}
                        </div>
                        <p className="col-start-2 text-sm font-semibold text-ink @2xl:col-start-auto">
                          {done ? (
                            t.result?.status === 'imported' ? (wasUndone(t) ? 'Import undone' : `${t.result.added} added`) : t.result?.status === 'nothing new' ? 'Nothing new' : t.result ? (leftOutLine(t) ?? 'Not imported') : 'Not imported'
                          ) : t.account_id === null ? (
                            ''
                          ) : (t.summary.new ?? 0) === 0 && (t.summary.duplicate ?? 0) > 0 ? (
                            'Nothing new: already in'
                          ) : (
                            [a.transactions ? `${a.transactions} new` : null, a.balances ? plural(a.balances, 'balance') : null, t.summary.duplicate ? `${t.summary.duplicate} already in` : null].filter(Boolean).join(', ') || '0 new'
                          )}
                        </p>
                        <div className="col-start-2 flex min-w-0 flex-wrap items-center gap-2 @2xl:col-start-auto @2xl:justify-end">
                          {whose && <WhoseStatement t={t} file={named} onAssign={s.assignTo} onCreated={() => {}} />}
                          {!done && !unread && !whose && !t.error && t.account_id === null && (t.proposal ? <NewAccount t={t} file={named} onAssign={s.assignTo} onCreated={() => {}} /> : <AccountChoice t={t} file={named} onAssign={s.assignTo} />)}
                          {firstOpen && (t.account_id !== null || waits) && (
                            <>
                              {!waits && ready && s.picked.includes(f.name) && <Badge tone="ok">Ready</Badge>}
                              <label className="inline-flex items-center gap-1.5 text-small text-muted">
                                <input type="checkbox" aria-label={`Import ${f.name}`} disabled={waits} checked={!waits && s.picked.includes(f.name)} onChange={(e) => s.pick(f.name, e.target.checked)} />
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
            </RowTable>
          </fieldset>
        )}
        {open.length > 0 && <p className="mt-2 text-small text-muted">Files that add nothing new, look like a copy of what is already there, or need an account are not ticked.</p>}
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
          format={!!asking.t.summary.read_as}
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
      {s.preview && (!done || s.importing) && (
        <div className="flex justify-end">
          <Button
            disabled={s.pickedFiles.length === 0 || s.busy}
            onClick={async () => {
              const r = await s.commit()
              if (r) onImported?.()
            }}
          >
            {s.importing ? 'Importing…' : `Import ${importLabel(chosen)}`}
          </Button>
        </div>
      )}
    </div>
  )
}
