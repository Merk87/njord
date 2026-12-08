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

// A ready card whose account Njord took from where this bank's files went before: the person may
// say it is another account. The card stays ready; answering assigns, and the line and control go.
export function NotThisAccount({ t, file, onAssign, onCreated }: { t: InboxTarget; file: string; onAssign: (t: InboxTarget, id: number) => void; onCreated: () => void }) {
  const [open, setOpen] = useState(false)
  const bank = t.summary.read_as
  return (
    <div className="mt-1">
      <p className="text-small text-muted">{`Njord chose this because ${bank ? `${bank}’s` : 'this bank’s'} files have gone there before.`}</p>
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
