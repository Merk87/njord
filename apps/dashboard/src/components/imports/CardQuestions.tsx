import { useState } from 'react'
import { isDemo } from '../../demo/mode'
import { useHousehold } from '../../lib/household'
import type { Account, ImportFormat, InboxTarget, Member } from '../../types'
import { Button, Select, PersonMark, initial } from '../ui'
import { ColumnsSheet } from './ColumnsSheet'
import { CreateAccountSheet } from './CreateAccountSheet'

// The questions a file card asks, answered inside the card. `strong` is the start page, where the
// card's buttons are ink (the accent belongs to the drop zone); in the Inbox they are plain.
type Look = { strong?: boolean }
const look = ({ strong }: Look) => (strong ? ('strong' as const) : ('ghost' as const))

const choiceLabel = (c: InboxTarget['choices'][number], members: Member[]) => {
  const owners = (c.owners ?? []).map((id) => members.find((m) => m.id === id)).filter((m): m is Member => !!m)
  return [c.name + (c.last4 ? ` ••${c.last4}` : ''), owners.length > 0 ? owners.map((m) => initial(m.name)).join(' ') : null].filter(Boolean).join(' · ')
}

// Pick any account for a file that matched none. With a proposal ("It’s one I have") the bank's own
// accounts come first, and the account Njord suggests is already chosen: Use it, or pick another.
// The list gives the last digits and the owners' initials; the one chosen shows the owners' marks.
export function AccountChoice({ t, file, onAssign, strong, current }: { t: InboxTarget; file: string; onAssign: (t: InboxTarget, id: number) => void; current?: number } & Look) {
  const { members } = useHousehold()
  const proposal = t.proposal ?? null
  const suggested = t.suggested_account_id ?? null
  const [value, setValue] = useState(current !== undefined ? String(current) : suggested === null ? '' : String(suggested))
  const option = (c: InboxTarget['choices'][number]) => (
    <option key={c.id} value={c.id}>
      {choiceLabel(c, members)}
    </option>
  )
  const bank = proposal ? t.choices.filter((c) => c.institution === proposal.institution) : []
  const others = proposal ? t.choices.filter((c) => c.institution !== proposal.institution) : t.choices
  const chosen = t.choices.find((c) => String(c.id) === value)
  const owners = (chosen?.owners ?? []).map((id) => members.find((m) => m.id === id)).filter((m): m is Member => !!m)
  return (
    <>
      <Select
        aria-label={proposal ? `It’s one I have (${file})` : `Account for ${file}`}
        className="w-full medium:w-64"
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
      {chosen && owners.length > 0 && (
        <span className="inline-flex items-center gap-1.5 text-small text-muted">
          {owners.map((m) => (
            <PersonMark key={m.id} people={members} id={m.id} name={m.name} />
          ))}
          {owners.map((m) => m.name).join(' and ')}
          {chosen.last4 ? ` · ••${chosen.last4}` : ''}
        </span>
      )}
      {chosen && suggested !== null && value === String(suggested) && (
        <Button variant={look({ strong })} onClick={() => onAssign(t, chosen.id)}>
          Use {chosen.name}
        </Button>
      )}
    </>
  )
}

// A file that matched no account, with Njord's proposal: make the account from the file, or say it
// is one that already exists. The demo only shows the proposal.
export function NewAccount({ t, file, onAssign, onCreated, strong, current }: { t: InboxTarget; file: string; onAssign: (t: InboxTarget, id: number) => void; onCreated: () => void; current?: number } & Look) {
  const { members } = useHousehold()
  const [open, setOpen] = useState(false)
  if (!t.proposal || isDemo()) return null
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <Button variant={look({ strong })} onClick={() => setOpen(true)}>
        Create this account
      </Button>
      <AccountChoice t={t} file={file} onAssign={onAssign} strong={false} current={current} />
      {open && (
        <CreateAccountSheet
          proposal={t.proposal}
          members={members}
          fileName={file}
          onClose={() => setOpen(false)}
          onCreated={(account: Account) => {
            setOpen(false)
            onCreated()
            onAssign(t, account.id)
          }}
        />
      )}
    </div>
  )
}

// The file could be more than one account: one button for each, the likely one first and marked,
// then a new account or any other. Nothing is chosen until the person does it. The demo only asks.
export function WhoseStatement({ t, file, onAssign, onCreated }: { t: InboxTarget; file: string; onAssign: (t: InboxTarget, id: number) => void; onCreated: () => void }) {
  const { members } = useHousehold()
  if (isDemo()) return null
  const likely = t.suggested_account_id ?? null
  const possible = (t.possible_account_ids ?? [])
    .flatMap((id) => t.choices.filter((c) => c.id === id))
    .sort((a, b) => Number(b.id === likely) - Number(a.id === likely))
  // The buttons above are the suggestion: the list below starts empty, with no "Use" of its own.
  const rest = { ...t, suggested_account_id: null }
  return (
    <div className="min-w-0">
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {possible.map((c) => {
          const owners = (c.owners ?? []).flatMap((id) => members.filter((m) => m.id === id).map((m) => m.name))
          return (
            <Button key={c.id} variant={c.id === likely ? 'strong' : 'ghost'} className="max-w-full flex-wrap gap-x-2 text-left wrap-anywhere" onClick={() => onAssign(t, c.id)}>
              <span>Use {c.name}</span>
              {owners.length > 0 && <span className="font-normal">{owners.join(' and ')}</span>}
              {c.id === likely && <span className="rounded-full border px-2 text-label">Likely</span>}
            </Button>
          )
        })}
      </div>
      {t.proposal ? (
        <NewAccount t={rest} file={file} onAssign={onAssign} onCreated={onCreated} />
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <AccountChoice t={rest} file={file} onAssign={onAssign} />
        </div>
      )}
    </div>
  )
}

// A CSV Njord has not seen: show it the columns once. When more than one bank's columns fit, ask
// which bank it is first (or, if it is none of them, show the columns).
export function UnknownCsv({
  held,
  banks,
  columns,
  onSaved,
  onChooseBank,
  strong,
}: {
  held: File | undefined
  banks: { id: number; bank: string }[]
  columns: number
  onSaved: () => void
  onChooseBank: (formatId: number) => void
} & Look) {
  const [open, setOpen] = useState(false)
  if (isDemo()) return null
  const ask = banks.length > 1
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      {ask &&
        banks.map((b) => (
          <Button key={b.id} variant={look({ strong })} aria-label={b.bank} onClick={() => onChooseBank(b.id)}>
            {b.bank}
          </Button>
        ))}
      {held && (
        <Button variant={ask ? 'ghost' : look({ strong })} onClick={() => setOpen(true)}>
          {ask ? 'Another bank' : 'Show Njord the columns'}
        </Button>
      )}
      {!ask && <span className="text-small text-muted">{columns} columns</span>}
      {open && held && (
        <ColumnsSheet
          file={held}
          onClose={() => setOpen(false)}
          onSaved={(format: ImportFormat) => {
            setOpen(false)
            // Several banks fit: the one just taught is the answer. Otherwise read it all again.
            if (ask) onChooseBank(format.id)
            else onSaved()
          }}
        />
      )}
    </div>
  )
}

// An account Njord chose by itself, from the balance it had reached or from where this bank's files
// went before: it says which, and the person may say it is another account. Answering assigns, and
// the line and control go.
export function NotThisAccount({ t, file, onAssign, onCreated }: { t: InboxTarget; file: string; onAssign: (t: InboxTarget, id: number) => void; onCreated: () => void }) {
  const [open, setOpen] = useState(false)
  const bank = t.summary.read_as
  return (
    <div className="mt-1">
      <p className="text-small text-muted">
        {t.matched_by === 'balance'
          ? 'Njord chose this because the file starts at the balance this account had reached.'
          : `Njord chose this because ${bank ? `${bank}’s` : 'this bank’s'} files have gone there before.`}
      </p>
      {open ? (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {t.proposal ? (
            <NewAccount t={t} file={file} onAssign={onAssign} onCreated={onCreated} current={t.account_id ?? undefined} />
          ) : (
            <AccountChoice t={t} file={file} onAssign={onAssign} current={t.account_id ?? undefined} />
          )}
        </div>
      ) : (
        <button type="button" onClick={() => setOpen(true)} className="mt-1 text-small font-semibold text-ink underline hover:no-underline focus-visible:outline-2 focus-visible:outline-accent">
          Not this account?
        </button>
      )}
    </div>
  )
}

// Another account was asked for and the file could not be read with it. Nothing of this file is
// imported until that read succeeds or the person goes back to what is on screen.
export function Unread({ t, chosen, busy, onRetry, onKeep }: { t: InboxTarget; chosen: number; busy: boolean; onRetry: () => void; onKeep: () => void }) {
  const name = t.choices.find((c) => c.id === chosen)?.name ?? 'the account you chose'
  return (
    <div className="mt-1 min-w-0">
      <p className="text-small text-warn">{`Njord could not read this file again with ${name}, so it will not be imported yet.`}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button variant="ghost" disabled={busy} onClick={onRetry}>
          Try again
        </Button>
        <Button variant="ghost" disabled={busy} onClick={onKeep}>
          {t.account_name ? `Keep ${t.account_name}` : 'Choose again'}
        </Button>
      </div>
    </div>
  )
}
