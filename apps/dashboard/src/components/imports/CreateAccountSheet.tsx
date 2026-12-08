import { useState, type ReactNode } from 'react'
import { api, errorText, ApiError } from '../../api/client'
import { ACCOUNT_TYPES, SINGLE_OWNER_TYPES } from '../../lib/labels'
import { CURRENCIES } from '../../lib/money'
import type { Account, InboxProposal, Member } from '../../types'
import { Button, ErrorText, Input, Modal, SegmentedControl, Select } from '../ui'

type Owner = { member_id: number; share_bp: number }

// Everyone owns the same share, in basis points summing to 10000; the remainder goes to the first
// person (three people: 3334, 3333, 3333).
export function equalShares(memberIds: number[]): Owner[] {
  const base = Math.floor(10000 / memberIds.length)
  const extra = 10000 - base * memberIds.length
  return memberIds.map((member_id, i) => ({ member_id, share_bp: base + (i === 0 ? extra : 0) }))
}

const SHARED = 'shared'
const ownerOf = (type: string) => (type === 'pension' ? 'A pension' : 'An ISA')

function FromFile() {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-label font-normal text-muted">
      <svg aria-hidden="true" viewBox="0 0 20 20" className="size-3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
        <path d="M5 2.5h6.5L15.5 6.5v11h-10.5z" />
        <path d="M11.5 2.5v4h4" />
      </svg>
      From the file
    </span>
  )
}

function Field({ label, fromFile, hint, error, children }: { label: string; fromFile?: boolean; hint?: ReactNode; error?: string | null; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 flex items-center gap-2 text-muted">
        {label}
        {fromFile && <FromFile />}
      </span>
      {children}
      {hint && !error && <span className="mt-1 block text-small text-muted">{hint}</span>}
    </label>
  )
}

// "Create this account" from a statement that matched none: Njord fills in what the file says,
// you check it and say whose it is. Nothing is made until Create.
export function CreateAccountSheet({
  proposal,
  members,
  fileName,
  onCreated,
  onClose,
}: {
  proposal: InboxProposal
  members: Member[]
  fileName?: string
  onCreated: (account: Account) => void
  onClose: () => void
}) {
  const [name, setName] = useState(proposal.name)
  const [institution, setInstitution] = useState(proposal.institution)
  const [currency, setCurrency] = useState(proposal.currency)
  const [type, setType] = useState(proposal.type)
  // 'shared' (everyone equally), a member's id, or '' (one person, not chosen yet).
  const [who, setWho] = useState<string>(members.length > 1 ? SHARED : members.length === 1 ? String(members[0].id) : '')
  const [busy, setBusy] = useState(false)
  const [nameError, setNameError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const single = SINGLE_OWNER_TYPES.includes(type)
  // An ISA or pension turns Shared off; whoever picked it has to choose the one owner.
  const choice = single && who === SHARED ? '' : who
  const owners: Owner[] = choice === SHARED ? equalShares(members.map((m) => m.id)) : choice ? [{ member_id: Number(choice), share_bp: 10000 }] : []
  const ready = name.trim() !== '' && institution.trim() !== '' && owners.length > 0 && !busy

  const digits = (proposal.ref ?? '').replace(/\D/g, '')
  const ending = digits.length >= 4 ? digits.slice(-4) : null
  const currencies = CURRENCIES.includes(proposal.currency) ? CURRENCIES : [proposal.currency, ...CURRENCIES]
  const who_options = [
    ...(members.length > 1 ? [{ value: SHARED, label: 'Shared', disabled: single }] : []),
    ...members.map((m) => ({ value: String(m.id), label: m.name })),
  ]

  async function create() {
    setBusy(true)
    setNameError(null)
    setError(null)
    try {
      const account = await api.post<Account>('/inbox/accounts', { name: name.trim(), type, currency, institution: institution.trim(), ref: proposal.ref, owners })
      onCreated(account)
    } catch (e) {
      // A name taken at that bank is about the name, and the way out is the existing account;
      // anything else is about the whole sheet.
      if (e instanceof ApiError && e.status === 409) setNameError(`${e.message.replace(/\.$/, '')}. Choose another name, or pick ${name.trim()} under “It’s one I have”.`)
      else setError(errorText(e))
      setBusy(false)
    }
  }

  return (
    <Modal title="Create this account" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (ready) void create()
        }}
      >
        <p className="text-sm text-muted">
          {fileName ? (
            <>
              From <span className="font-mono text-small">{fileName}</span>.{' '}
            </>
          ) : null}
          Check the details; you can change them later.
        </p>
        <Field label="Name" fromFile={name === proposal.name} hint="You can change it later." error={nameError}>
          <Input
            value={name}
            onChange={(e) => {
              setName(e.target.value)
              setNameError(null)
            }}
            aria-invalid={nameError ? true : undefined}
            aria-describedby={nameError ? 'create-account-name-error' : undefined}
            maxLength={120}
          />
          {nameError && (
            <p id="create-account-name-error" role="alert" className="mt-1 text-sm text-danger">
              {nameError}
            </p>
          )}
        </Field>
        <div className="grid gap-4 medium:grid-cols-2">
          <Field label="Bank" fromFile={institution === proposal.institution}>
            <Input
              value={institution}
              onChange={(e) => {
                setInstitution(e.target.value)
                setNameError(null)
              }}
              maxLength={100} // an institution's name, as the server keeps it
            />
          </Field>
          <Field label="Currency" fromFile={currency === proposal.currency}>
            <Select value={currency} onChange={(e) => setCurrency(e.target.value)}>
              {currencies.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Type" hint={type === proposal.type ? 'Njord guessed this from the file. Change it if it is not right.' : `Changed from ${ACCOUNT_TYPES.find(([v]) => v === proposal.type)?.[1] ?? proposal.type}.`}>
          <Select value={type} onChange={(e) => setType(e.target.value)}>
            {ACCOUNT_TYPES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <div>
          <p className="mb-1 text-sm text-muted">Whose is it?</p>
          <SegmentedControl label="Whose is it?" options={who_options} value={choice} onChange={setWho} className="flex-wrap" />
          {single && <p className="mt-1 text-small text-muted">{ownerOf(type)} belongs to one person, so it cannot be shared.</p>}
          {single && choice === '' && <p className="mt-1 text-small text-warn">Choose whose it is.</p>}
          {!single && choice === SHARED && <p className="mt-1 text-small text-muted">Shared equally between everyone.</p>}
        </div>
        {ending && <p className="text-sm text-muted">Account ending {ending}. Later statements from it go straight to this account.</p>}
        {error && <ErrorText>{error}</ErrorText>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={!ready}>
            Create
          </Button>
        </div>
      </form>
    </Modal>
  )
}
