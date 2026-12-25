import clsx from 'clsx'
import { isDemo } from '../../demo/mode'
import { addedByTarget, plural, wasImported } from '../../pages/inbox/useStatements'
import type { InboxFile, InboxTarget } from '../../types'
import { Button } from '../ui'
import { AccountChoice, NewAccount, NotThisAccount, Unread, UnknownCsv, WhoseStatement } from './CardQuestions'
import { asksWhose, endsLine, kindOf, leftOutLine, partLine, partName, partOf, period, proposalDetail, WHOSE_LINE, WHOSE_TITLE, type Card, type CardState } from './fileCards'

// What a card does with its file. The cards do not fetch anything: the page that holds them does.
export interface CardActions {
  assign: (t: InboxTarget, accountId: number) => void
  remove: (name: string) => void
  pick: (name: string, on: boolean) => void
  chooseBank: (name: string, formatId: number) => void
  reread: () => void
  created: () => void
  undo?: (t: InboxTarget, name: string) => void
  // For a part waiting on an answer that could not be read: try it again, or give it up.
  keep: (key: string) => void
}
export interface Waiting {
  unread: Record<string, number>
  busy: boolean
}

const BADGE: Record<CardState, { word: string; style: string }> = {
  reading: { word: 'Reading', style: 'border-line text-muted' },
  ready: { word: 'Ready', style: 'border-ok text-ok' },
  review: { word: 'Needs you', style: 'border-warn text-warn' },
  unread: { word: 'Needs you', style: 'border-warn text-warn' },
  whose: { word: 'Needs you', style: 'border-warn text-warn' },
  'new-account': { word: 'New account', style: 'border-ink bg-ink text-page' },
  'pick-account': { word: 'Needs you', style: 'border-warn text-warn' },
  'unknown-csv': { word: 'Needs you', style: 'border-warn text-warn' },
  'which-bank': { word: 'Needs you', style: 'border-warn text-warn' },
  'left-out': { word: 'Left out', style: 'border-line text-muted' },
  imported: { word: 'Imported', style: 'border-ok text-ok' },
  undone: { word: 'Undone', style: 'border-line text-muted' },
}

// The mark on the file glyph: the state a second way, besides the badge's words and the edge.
const MARK: Record<CardState, { style: string; path: string }> = {
  reading: { style: 'bg-surface text-muted ring-1 ring-line', path: 'M10 4.5a5.5 5.5 0 1 0 5.5 5.5' },
  ready: { style: 'bg-ok text-page', path: 'm6 10.5 2.6 2.6L14 7.5' },
  review: { style: 'bg-warn text-page', path: 'M10 5.5v5.5M10 14v.2' },
  unread: { style: 'bg-warn text-page', path: 'M10 5.5v5.5M10 14v.2' },
  whose: { style: 'bg-warn text-page', path: 'M10 5.5v5.5M10 14v.2' },
  'new-account': { style: 'bg-ink text-page', path: 'M10 5.5v9M5.5 10h9' },
  'pick-account': { style: 'bg-warn text-page', path: 'M10 5.5v5.5M10 14v.2' },
  'unknown-csv': { style: 'bg-warn text-page', path: 'M10 5.5v5.5M10 14v.2' },
  'which-bank': { style: 'bg-warn text-page', path: 'M10 5.5v5.5M10 14v.2' },
  'left-out': { style: 'bg-surface text-muted ring-1 ring-line', path: 'M6 10h8' },
  imported: { style: 'bg-ok text-page', path: 'm6 10.5 2.6 2.6L14 7.5' },
  undone: { style: 'bg-surface text-muted ring-1 ring-line', path: 'M7.5 6 5 8.5 7.5 11M5 8.5h6a3.5 3.5 0 0 1 0 7H8' },
}

const EDGE: Partial<Record<CardState, string>> = {
  review: 'border-l-warn',
  unread: 'border-l-warn',
  whose: 'border-l-warn',
  'pick-account': 'border-l-warn',
  'unknown-csv': 'border-l-warn',
  'which-bank': 'border-l-warn',
  'new-account': 'border-l-ink',
}

function Glyph({ name, state }: { name: string; state: CardState }) {
  const mark = MARK[state]
  return (
    <span aria-hidden="true" className="relative grid h-12 w-10 shrink-0 place-items-end justify-items-center rounded-control bg-surface-2 pb-1.5 text-label font-bold text-muted">
      {kindOf(name)}
      <span className={clsx('absolute left-1 top-1 grid size-4.5 place-items-center rounded-full', mark.style)}>
        <svg viewBox="0 0 20 20" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d={mark.path} />
        </svg>
      </span>
    </span>
  )
}

const Dot = () => (
  <span aria-hidden="true" className="px-1 text-muted">
    ·
  </span>
)

function Check() {
  return (
    <svg aria-hidden="true" viewBox="0 0 20 20" className="inline size-3.5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
      <path d="m5 10.5 3.2 3.2L15 6.8" />
    </svg>
  )
}

const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1)

// The words under the title: the period, what is new, how the statement ends, which bank's columns
// read it, and what happens to its balances (a quiet line: it never makes the card a question).
function Details({ t, state, main = true }: { t: InboxTarget; state: CardState; main?: boolean }) {
  const s = t.summary
  const ends = endsLine(t)
  const result = t.result
  const counts =
    state === 'ready' || state === 'review'
      ? [s.new ? `${s.new} new` : null, s.duplicate ? `${s.duplicate} already in` : null].filter(Boolean).join(', ')
      : ''
  // After the import, what the import said; before it, what it will do (for a file that will go in).
  const balanceNote = result ? (result.status === 'imported' ? result.balance_note : null) : state === 'ready' || state === 'review' ? s.balance_note : null
  const noRunningBalance = result?.status === 'imported' && result.added > 0 && result.balances_recorded === false && !balanceNote && (s.read_as || /CSV/i.test(t.kind))
  const read = [s.read_as ? `Read as a ${s.read_as} CSV` : null, noRunningBalance ? 'Njord found no running balance, so no balances were recorded' : null].filter(Boolean)
  const mid = [period(t), counts].filter(Boolean)
  return (
    <>
      {main && mid.length > 0 && (
        <p className="text-sm text-ink">
          {mid.map((m, i) => (
            <span key={i}>
              {i > 0 && <Dot />}
              {m}
            </span>
          ))}
          {ends && (state === 'ready' || state === 'review') && (
            <>
              <Dot />
              <span className={clsx('inline-flex items-center gap-1', ends.ok === true ? 'font-semibold text-ok' : ends.ok === false ? 'font-semibold text-warn' : 'text-muted')}>
                {ends.ok === true && <Check />}
                {lower(ends.text)}
              </span>
            </>
          )}
        </p>
      )}
      {read.length > 0 && <p className="text-small text-muted">{read.join(' · ')}</p>}
      {balanceNote && <p className="text-small text-muted">{balanceNote}</p>}
      {(s.warnings ?? []).map((w) => (
        <p key={w} role="status" className="text-small text-warn">
          {w}
        </p>
      ))}
    </>
  )
}

// What the import added, as the import says (the same counts the Undo confirm repeats).
const addedLine = (t: InboxTarget) => {
  const added = addedByTarget(t)
  return { tx: added.transactions, bal: added.balances }
}

// A warned account (it looks like a copy of what is already in) is waved through for the whole
// file. When several accounts of one file are warned, the first card has the one button and says so.
function Review({ file, t, strong, onPick }: { file: InboxFile; t: InboxTarget; strong: boolean; onPick: () => void }) {
  const warned = file.targets.filter((x) => !x.result && x.account_id !== null && !x.error && x.summary.can_commit && (x.summary.new ?? 0) > 0 && (x.summary.warnings ?? []).length > 0)
  const name = (x: InboxTarget) => x.account_name ?? file.name
  // Waving the file through would tick it, and a file with an open "whose" cannot be ticked.
  if (file.targets.some(asksWhose)) return <p className="mt-3 text-small text-muted">Say whose statement the rest of this file is first.</p>
  if (warned[0] !== t) return <p className="mt-3 text-small text-muted">{`One answer for the whole file: use the button on ${name(warned[0] ?? t)}.`}</p>
  return (
    <div className="mt-3">
      <Button variant={strong ? 'strong' : 'ghost'} onClick={onPick}>{`Import ${warned.map(name).join(' and ')} anyway`}</Button>
      {warned.length > 1 && <p className="mt-1 text-small text-muted">These accounts are in one file, so one answer covers them all.</p>}
    </div>
  )
}

// One file's card: what Njord will do with it, or the one thing it cannot know. Questions are
// answered inside the card. The same card is on the start page and in the Inbox's step 1.
export function FileCard({ card, variant, held, actions, waiting }: { card: Card; variant: 'start' | 'inbox'; held: File | undefined; actions: CardActions; waiting: Waiting }) {
  const { entry, state } = card
  const { file, target: t } = entry
  const strong = variant === 'start'
  const badge = BADGE[state]
  const part = t ? partOf(file, t) : null
  const named = t ? partName(file, t) : file.name
  const done = state === 'imported' || state === 'undone'
  const bank = t ? t.choices.find((c) => c.id === t.account_id)?.institution : undefined

  let title: string
  let sub: string | null = null
  let line: string | null = null
  if (state === 'reading') {
    title = `Reading ${file.name}…`
    line = 'Working out which bank and account it is.'
  } else if (state === 'unknown-csv') {
    title = 'A CSV Njord does not know yet'
    line = 'Njord has not seen this bank’s CSV before. Show it which column is which, once, and the next file from this bank goes straight through.'
  } else if (state === 'which-bank') {
    const names = (file.format_needed?.banks ?? []).map((b) => b.bank)
    title = 'Which bank is this?'
    line = `${names.length > 2 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names.join(' and ')} export CSVs with the same columns, so Njord cannot tell from the file.`
  } else if (!t) {
    title = file.error ? `Njord cannot read this ${kindOf(file.name) === 'File' ? 'file' : kindOf(file.name)}` : 'Njord found nothing in this file'
    line = file.error
  } else if (state === 'whose') {
    title = WHOSE_TITLE
    sub = t.kind
    line = WHOSE_LINE
  } else if (state === 'new-account' && t.proposal) {
    title = `New account: ${t.proposal.name}`
    sub = proposalDetail(t.proposal)
    line = 'Njord has no account with this number yet.'
  } else if (state === 'pick-account') {
    title = 'Which account is this?'
    sub = t.kind
  } else {
    title = t.account_name ?? file.name
    sub = bank ?? t.kind
    if (state === 'left-out') line = leftOutLine(t)
  }

  const added = t && done ? addedLine(t) : null
  const addedText = added ? [added.tx > 0 ? `${plural(added.tx, 'payment')} added` : null, added.bal > 0 ? plural(added.bal, 'balance') : null].filter(Boolean).join(', ') || 'Nothing added' : ''
  const removedText = added ? [added.tx > 0 ? plural(added.tx, 'payment') : null, added.bal > 0 ? plural(added.bal, 'balance') : null].filter(Boolean).join(' and ') || 'payments' : ''
  // No account yet: the card says when the file is from, not what it would add to one.
  const unassigned = state === 'whose' || state === 'new-account' || state === 'pick-account'
  const unreadablePdf = state === 'left-out' && !t && !!file.error && kindOf(file.name) === 'PDF'

  return (
    <article
      aria-label={file.name}
      className={clsx(
        'grid grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-x-3.5 gap-y-0.5 rounded-tile-compact bg-surface p-4 shadow-tile medium:rounded-tile medium:px-5',
        EDGE[state] && `border-l-[3px] ${EDGE[state]}`,
        (state === 'left-out' || state === 'undone') && 'bg-surface/70',
      )}
    >
      <Glyph name={file.name} state={state} />
      <div className="min-w-0">
        <p className={clsx('text-heading font-semibold leading-snug', state === 'left-out' || state === 'undone' ? 'text-muted' : 'text-ink')}>
          {title}
          {sub && ' '}
          {sub && <span className="text-sm font-normal text-muted">{`· ${sub}`}</span>}
        </p>
        {part && <p className="text-sm font-semibold text-ink wrap-anywhere">{partLine(part)}</p>}
        {state === 'undone' && t ? (
          <p className="text-sm text-muted">
            {`The ${removedText} it added ${added && added.tx + added.bal > 1 ? 'were' : 'was'} removed. Add the file again to import it.`}
          </p>
        ) : (
          <>
            {t && !done && !unassigned && <Details t={t} state={state} />}
            {line && <p className={clsx('text-sm', state === 'left-out' && !t && file.error ? 'text-ink' : 'text-muted')}>{line}</p>}
            {unreadablePdf && <p className="text-sm text-muted">Download the CSV from your bank instead: any bank’s CSV works.</p>}
            {t && (state === 'new-account' || state === 'whose') && (t.summary.new ?? 0) > 0 && <p className="text-sm text-ink">{plural(t.summary.new ?? 0, 'payment')}</p>}
            {t && unassigned && period(t) && <p className="text-sm text-ink">{period(t)}</p>}
            {t && done && (
              <p className="text-sm text-ink">
                {[period(t), addedText].filter(Boolean).join(' · ')}
                {(t.summary.duplicate ?? 0) > 0 && ` · ${t.summary.duplicate} already in`}
              </p>
            )}
            {t && done && <Details t={{ ...t, summary: { ...t.summary, warnings: [] } }} state={state} main={false} />}
          </>
        )}
        <p className="mt-0.5 truncate font-mono text-label text-muted">{file.name}</p>
        {state === 'whose' && t && <WhoseStatement t={t} file={named} onAssign={actions.assign} onCreated={actions.created} />}
        {state === 'new-account' && t && <NewAccount t={t} file={named} onAssign={actions.assign} onCreated={actions.created} strong={strong} />}
        {state === 'pick-account' && t && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <AccountChoice t={t} file={named} onAssign={actions.assign} strong={strong} />
          </div>
        )}
        {(state === 'unknown-csv' || state === 'which-bank') && file.format_needed && (
          <UnknownCsv
            held={held}
            banks={file.format_needed.banks}
            columns={file.format_needed.header.length}
            onSaved={actions.reread}
            onChooseBank={(id) => actions.chooseBank(file.name, id)}
            strong={strong}
          />
        )}
        {t && ((state === 'ready' && t.matched_by === 'format') || ((state === 'ready' || state === 'review') && t.matched_by === 'balance')) && !isDemo() && (
          <NotThisAccount t={t} file={named} onAssign={actions.assign} onCreated={actions.created} />
        )}
        {state === 'unread' && t && <Unread t={t} chosen={waiting.unread[t.key]} busy={waiting.busy} onRetry={actions.reread} onKeep={() => actions.keep(t.key)} />}
        {state === 'review' && t && <Review file={file} t={t} strong={strong} onPick={() => actions.pick(file.name, true)} />}
      </div>
      <div className="flex flex-col items-end gap-2">
        <span className={clsx('inline-block whitespace-nowrap rounded-full border px-2 py-0.5 text-label font-semibold', badge.style)}>{badge.word}</span>
        {state === 'imported' && t && typeof t.result?.batch_id === 'number' && !isDemo() && actions.undo && (
          <Button variant="ghost" className="px-2.5 py-1" aria-label={`Undo ${file.name}`} onClick={() => actions.undo?.(t, file.name)}>
            Undo
          </Button>
        )}
        {/* An imported part goes by Undo: taking its file off the screen would take Undo with it. */}
        {entry.first && state !== 'reading' && !wasImported(file) && (
          <Button variant="ghost" className="border-transparent bg-transparent px-2.5 py-1 text-muted" aria-label={`Remove ${file.name}`} onClick={() => actions.remove(file.name)}>
            Remove
          </Button>
        )}
      </div>
    </article>
  )
}
