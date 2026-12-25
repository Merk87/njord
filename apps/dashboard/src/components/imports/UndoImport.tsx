import { useState } from 'react'
import { api, ApiError, errorText } from '../../api/client'
import { Button, ErrorText, Modal } from '../ui'

export interface Removed { transactions: number; balances: number }

const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

// "The 84 payments and 29 balances it added are removed."
export function removedLine({ transactions, balances }: Removed): string {
  const parts = [transactions > 0 ? count(transactions, 'payment') : null, balances > 0 ? count(balances, 'balance') : null].filter(Boolean)
  const body = parts.length > 0 ? parts.join(' and ') : 'nothing'
  return `The ${body} it added ${transactions + balances === 1 ? 'is' : 'are'} removed.`
}

const list = new Intl.ListFormat('en-GB', { style: 'long', type: 'conjunction' })
// "Joint Savings, Kite Card and Sam Current"
export const nameList = (names: string[]) => list.format(names)
const WORDS = ['', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']

// "It added to 3 accounts: A, B and C. Undoing removes them from all three." Only when it was several.
export function accountsLine(accounts: string[]): string | null {
  if (accounts.length < 2) return null
  const n = accounts.length
  return `It added to ${n} accounts: ${nameList(accounts)}. Undoing removes them from ${n === 2 ? 'both' : `all ${WORDS[n] || n}`}.`
}

// Confirms undoing one import: it repeats exactly what goes (and which file, when known), and the
// one filled button is the destructive one. `onDone` gets the counts the server says it removed.
// `format`: the file was read through a saved format, whose columns can be mapped again.
export function UndoImport({
  batchId,
  transactions,
  balances,
  fileName,
  detail,
  accounts = [],
  format = false,
  onDone,
  onCancel,
  onAlreadyUndone,
}: {
  batchId: number
  transactions: number
  balances: number
  fileName?: string
  detail?: string
  accounts?: string[] // every account the import touched; named when there are several
  format?: boolean
  onDone: (removed: Removed) => void
  onCancel: () => void
  onAlreadyUndone?: () => void // given: a 409 (undone elsewhere) closes the dialog through this instead of showing the error
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function undo() {
    setBusy(true)
    setError(null)
    try {
      onDone(await api.delete<Removed>(`/imports/${batchId}`))
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && onAlreadyUndone) return onAlreadyUndone()
      setError(errorText(e)) // a 409 says "This import was already undone"
      setBusy(false)
    }
  }
  return (
    <Modal title="Undo this import?" onClose={onCancel}>
      <p className="text-sm text-ink">
        {removedLine({ transactions, balances })}
        {format && ' Map the columns again afterwards if they were wrong.'}
      </p>
      {(fileName || detail) && (
        <p className="mt-3 text-small text-muted">
          {fileName && <strong className="font-semibold text-ink">{fileName}</strong>}
          {fileName && detail ? ' · ' : ''}
          {detail}
        </p>
      )}
      {accountsLine(accounts) && <p className="mt-3 text-sm text-ink">{accountsLine(accounts)}</p>}
      {error && (
        <div className="mt-3">
          <ErrorText>{error}</ErrorText>
        </div>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button variant="danger-strong" onClick={undo} disabled={busy}>
          Undo import
        </Button>
      </div>
    </Modal>
  )
}
