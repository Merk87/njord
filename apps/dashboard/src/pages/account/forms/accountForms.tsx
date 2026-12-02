import { useState, type FormEvent } from 'react'
import { api, ApiError } from '../../../api/client'
import OwnerShares, { isCompleteOwnership, type ShareValues } from '../../../components/OwnerShares'
import { Button, ErrorText, Input, Label, Modal, Select } from '../../../components/ui'
import { CURRENCIES } from '../../../lib/money'
import { parsePercent } from '../../../lib/shares'
import { useApi } from '../../../lib/useApi'
import type { Account, Institution, Member } from '../../../types'

// Moved from the old Accounts page: the add-account form and the delete dialog.

export const TYPES: [string, string][] = [
  ['current', 'Current account'], ['savings', 'Savings account'], ['cash_isa', 'Cash ISA'],
  ['stocks_isa', 'Stocks & Shares ISA'], ['investment', 'Investment account'], ['pension', 'Pension'],
  ['property', 'Property'], ['other_asset', 'Other asset'], ['credit_card', 'Credit card'],
  ['mortgage', 'Mortgage'], ['loan', 'Loan'], ['other_liability', 'Other liability'],
]
const NEW = '__new__'

export function ownersPayload(values: ShareValues) {
  return Object.entries(values)
    .map(([id, text]) => ({ member_id: Number(id), share_bp: parsePercent(text) ?? 0 }))
    .filter((o) => o.share_bp > 0)
}

function initialShares(members: Member[]): ShareValues {
  return Object.fromEntries(members.map((m, i) => [m.id, i === 0 ? '100' : '0']))
}

interface Usage { snapshots: number; transactions: number; positions: number; flows: number }

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

// Deleting erases the history; closing keeps it. The dialog says exactly what would go.
export function DeleteDialog({ account, onClose, onDeleted }: { account: Account; onClose: () => void; onDeleted: () => void }) {
  const usage = useApi<Usage>(`/accounts/${account.id}/usage`)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  async function remove() {
    setBusy(true)
    setError(null)
    try {
      await api.delete(`/accounts/${account.id}`)
      onDeleted()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not reach the server')
    } finally {
      setBusy(false)
    }
  }
  const u = usage.data
  return (
    <Modal title={`Delete ${account.name}?`} onClose={onClose}>
      <div className="space-y-3 text-sm text-ink">
        {u ? (
          <p>
            This permanently erases <strong>{`${plural(u.snapshots, 'balance')}, ${plural(u.transactions, 'transaction')} and ${plural(u.positions, 'share line')}`}</strong> of this account. It cannot be undone.
          </p>
        ) : (
          <p className="text-muted">Checking what belongs to this account…</p>
        )}
        {u && u.flows > 0 && <p className="text-muted">{`${plural(u.flows, 'scheduled flow')} ${u.flows === 1 ? 'is' : 'are'} kept but no longer linked to it.`}</p>}
        <p className="text-muted">Closing the account keeps its history and only stops it counting from today. Delete when it should never have been there.</p>
        {(error || usage.error) && <ErrorText>{error ?? usage.error}</ErrorText>}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="danger" disabled={busy || !u} onClick={() => void remove()}>Delete permanently</Button>
        </div>
      </div>
    </Modal>
  )
}


// Adds an account (and, if needed, its institution). Calls onAdded with nothing else to do.
export function AddAccountForm({ members, onAdded }: { members: Member[]; onAdded: () => void }) {
  const memberList = members
  const institutions = useApi<Institution[]>('/institutions')

  const [institution, setInstitution] = useState('')
  const [newInstitution, setNewInstitution] = useState('')
  const [name, setName] = useState('')
  const [type, setType] = useState('current')
  const [currency, setCurrency] = useState('GBP')
  const [shares, setShares] = useState<ShareValues | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const effectiveShares = shares ?? initialShares(memberList)
  const institutionList = institutions.data ?? []
  const chosen = institution || (institutionList[0] ? String(institutionList[0].id) : NEW)
  const creatingInstitution = chosen === NEW
  const ready = name.trim() !== '' && isCompleteOwnership(effectiveShares) && (!creatingInstitution || newInstitution.trim() !== '')

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      let institutionId = Number(chosen)
      if (creatingInstitution) {
        const created = await api.post<Institution>('/institutions', { name: newInstitution.trim() })
        institutionId = created.id
      }
      await api.post('/accounts', { institution_id: institutionId, name: name.trim(), type, currency, owners: ownersPayload(effectiveShares) })
      setName('')
      setNewInstitution('')
      setShares(null)
      institutions.reload()
      onAdded()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not reach the server')
    } finally {
      setBusy(false)
    }
  }

  return (
        <form onSubmit={submit} className="space-y-3">
          <div className="grid gap-3 medium:grid-cols-2">
            <Label text="Institution">
              <Select value={chosen} onChange={(e) => setInstitution(e.target.value)}>
                {institutionList.map((i) => (
                  <option key={i.id} value={i.id}>{i.name}</option>
                ))}
                <option value={NEW}>New institution…</option>
              </Select>
            </Label>
            {creatingInstitution && (
              <Label text="New institution name">
                <Input kind="text" maxLength={100} value={newInstitution} onChange={(e) => setNewInstitution(e.target.value)} />
              </Label>
            )}
            <Label text="Account name">
              <Input kind="text" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            </Label>
            <Label text="Type">
              <Select value={type} onChange={(e) => setType(e.target.value)}>
                {TYPES.map(([key, label]) => (
                  <option key={key} value={key}>{label}</option>
                ))}
              </Select>
            </Label>
            <Label text="Currency">
              <Select value={currency} onChange={(e) => setCurrency(e.target.value)}>
                {CURRENCIES.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </Select>
            </Label>
          </div>
          <OwnerShares members={memberList} values={effectiveShares} onChange={setShares} />
          {error && <ErrorText>{error}</ErrorText>}
          <Button type="submit" disabled={!ready || busy}>Add account</Button>
        </form>
  )
}

export function AddAccountDialog({ members, onClose, onAdded }: { members: Member[]; onClose: () => void; onAdded: () => void }) {
  return (
    <Modal title="Add an account" onClose={onClose}>
      <AddAccountForm members={members} onAdded={onAdded} />
    </Modal>
  )
}

export type { Account }
