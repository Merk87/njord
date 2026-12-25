import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import { HouseholdProvider } from '../../lib/household'
import type { Account } from '../../types'
import { TransactionCsv } from './TransactionCsv'

const accounts = [{ id: 1, institution: 'Barclays', name: 'Current', currency: 'GBP', status: 'active', type: 'current', kind: 'asset', owners: [] }] as unknown as Account[]
const previewBody = {
  file_sha256: 'x', profile: 'barclays', can_commit: true, counts: { new: 1, duplicate: 0, error: 0 },
  rows: [{ line: 2, status: 'new', posted_on: '2026-11-15', amount_minor: -1250, description: 'TESCO STORES', category: 'Groceries', message: '' }],
}
const members = [{ id: 1, name: 'Alex' }, { id: 2, name: 'Sam' }]
const serveMembers = (list: Promise<unknown>) =>
  vi.mocked(api.get).mockImplementation((path: string) => (path === '/members' ? list : Promise.resolve(null)) as Promise<never>)
const mount = (list = accounts) => render(<HouseholdProvider><TransactionCsv accounts={list} onDone={() => {}} /></HouseholdProvider>)
const accountList = () => screen.getByLabelText(/Import into account/)
const fileInput = () => screen.getByLabelText(/Yonder or Barclays CSV/)
// A one-person household: the only account list entry is chosen once the members have arrived.
const show = async () => {
  serveMembers(Promise.resolve(members.slice(0, 1)))
  mount()
  await waitFor(() => expect(accountList()).toHaveValue('1'))
}

beforeEach(() => vi.resetAllMocks())

describe('Which account the file goes into (FR-011)', () => {
  const two = [
    { ...accounts[0], id: 1, name: 'Alex Current' },
    { ...accounts[0], id: 2, name: 'Sam Current' },
  ]
  const csv = () => new File(['x'], 'barclays.csv', { type: 'text/csv' })
  const importButton = () => screen.queryByRole('button', { name: /^import/i })
  const showTwoPeople = async () => {
    serveMembers(Promise.resolve(members))
    mount(two)
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/members'))
  }

  it('starts with no account chosen when there are two people', async () => {
    await showTwoPeople()
    expect(accountList()).toHaveDisplayValue('Choose the account…')
  })

  it('sends nothing for a file picked before an account, and says to choose one', async () => {
    await showTwoPeople()
    await userEvent.upload(fileInput(), csv())
    expect(screen.getByText('Choose the account this file belongs to.')).toBeInTheDocument()
    expect(api.upload).not.toHaveBeenCalled()
    expect(importButton()).not.toBeInTheDocument()
  })

  it('previews and imports the same file into the account then chosen', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(previewBody).mockResolvedValueOnce({ batch_id: 1, added: 1 })
    await showTwoPeople()
    const file = csv()
    await userEvent.upload(fileInput(), file)
    await userEvent.selectOptions(accountList(), 'Sam Current (Barclays)')
    await screen.findByText(/1 new, 0 already imported/)
    expect(api.upload).toHaveBeenCalledExactlyOnceWith('/imports/transactions/preview?account_id=2', file)
    expect(screen.queryByText('Choose the account this file belongs to.')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /import 1 new/i }))
    await waitFor(() => expect(api.upload).toHaveBeenLastCalledWith('/imports/transactions/commit?account_id=2', file))
  })

  it('removes the preview and the Import button on going back to no account', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(previewBody)
    await showTwoPeople()
    await userEvent.upload(fileInput(), csv())
    await userEvent.selectOptions(accountList(), 'Sam Current (Barclays)')
    await screen.findByText(/1 new, 0 already imported/)
    await userEvent.selectOptions(accountList(), 'Choose the account…')
    expect(screen.queryByText(/1 new, 0 already imported/)).not.toBeInTheDocument()
    expect(importButton()).not.toBeInTheDocument()
    expect(api.upload).toHaveBeenCalledTimes(1)
  })

  it('ignores a preview that arrives after going back to no account', async () => {
    let answer: (v: unknown) => void = () => {}
    vi.mocked(api.upload).mockReturnValueOnce(new Promise((resolve) => { answer = resolve }))
    await showTwoPeople()
    await userEvent.upload(fileInput(), csv())
    await userEvent.selectOptions(accountList(), 'Sam Current (Barclays)')
    await userEvent.selectOptions(accountList(), 'Choose the account…')
    await act(async () => answer(previewBody))
    expect(importButton()).not.toBeInTheDocument()
  })

  it('has the first account chosen from the start with one person', async () => {
    serveMembers(Promise.resolve(members.slice(0, 1)))
    mount(two)
    await waitFor(() => expect(accountList()).toHaveDisplayValue('Alex Current (Barclays)'))
  })

  it('chooses nothing while members load, then previews a waiting file for a lone person', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(previewBody)
    let arrive: (v: unknown) => void = () => {}
    serveMembers(new Promise((resolve) => { arrive = resolve }))
    mount(two)
    expect(accountList()).toHaveDisplayValue('Choose the account…')
    const file = csv()
    await userEvent.upload(fileInput(), file)
    expect(api.upload).not.toHaveBeenCalled()
    await act(async () => arrive(members.slice(0, 1)))
    await screen.findByText(/1 new, 0 already imported/)
    expect(api.upload).toHaveBeenCalledExactlyOnceWith('/imports/transactions/preview?account_id=1', file)
  })
})

describe('One file for one account (moved from Transactions)', () => {
  it('previews an uploaded file for the chosen account before importing anything', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(previewBody).mockResolvedValueOnce({ batch_id: 1, added: 1 })
    await show()
    const file = new File(['x'], 'barclays.csv', { type: 'text/csv' })
    await userEvent.upload(screen.getByLabelText(/Yonder or Barclays CSV/), file)
    await screen.findByText(/1 new, 0 already imported/)
    expect(api.upload).toHaveBeenCalledWith('/imports/transactions/preview?account_id=1', file)
    await userEvent.click(screen.getByRole('button', { name: /import 1 new/i }))
    await waitFor(() => expect(api.upload).toHaveBeenLastCalledWith('/imports/transactions/commit?account_id=1', file))
    expect(await screen.findByRole('status')).toHaveTextContent('Imported 1 new transaction')
  })

  it('blocks the import when the file has errors', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce({ ...previewBody, can_commit: false, counts: { new: 0, duplicate: 0, error: 1 }, rows: [{ line: 2, status: 'error', posted_on: null, amount_minor: null, description: '', category: null, message: 'not a valid amount' }] })
    await show()
    await userEvent.upload(screen.getByLabelText(/Yonder or Barclays CSV/), new File(['x'], 'b.csv'))
    expect(await screen.findByRole('button', { name: /import 0 new/i })).toBeDisabled()
    expect(screen.getByText('not a valid amount')).toBeInTheDocument()
  })

  it('says quietly when the file’s balances will not be recorded, and still lets it in', async () => {
    const note = 'Njord will not record balances from this file: this file has no balance column.'
    vi.mocked(api.upload).mockResolvedValueOnce({ ...previewBody, profile: 'format:3', warnings: [], balance_note: note })
    await show()
    await userEvent.upload(screen.getByLabelText(/Yonder or Barclays CSV/), new File(['x'], 'kite.csv'))
    expect(await screen.findByText(note)).toHaveClass('text-muted')
    expect(screen.getByRole('button', { name: /import 1 new/i })).toBeEnabled()
  })

})

describe('Transactions with a multi-account file', () => {
  it('asks which account in the file to import and sends the choice with the commit', async () => {
    const multi = { ...previewBody, can_commit: false, needs_account_choice: true, rows: [], counts: { new: 0, duplicate: 0, error: 0 }, file_accounts: [{ value: '20-00-00 11111111', count: 2 }, { value: '20-00-00 22222222', count: 1 }] }
    const chosen = { ...previewBody, file_accounts: multi.file_accounts, needs_account_choice: false }
    vi.mocked(api.upload).mockResolvedValueOnce(multi).mockResolvedValueOnce(chosen).mockResolvedValueOnce({ batch_id: 1, added: 1 })
    await show()
    const file = new File(['x'], 'b.csv')
    await userEvent.upload(screen.getByLabelText(/Yonder or Barclays CSV/), file)
    await userEvent.selectOptions(await screen.findByLabelText(/several accounts/i), '20-00-00 22222222')
    await waitFor(() => expect(api.upload).toHaveBeenCalledWith('/imports/transactions/preview?account_id=1&file_account=20-00-00%2022222222', file))
    await userEvent.click(await screen.findByRole('button', { name: /import 1 new/i }))
    await waitFor(() => expect(api.upload).toHaveBeenLastCalledWith('/imports/transactions/commit?account_id=1&file_account=20-00-00%2022222222', file))
  })

  it('accepts a statement PDF and shows its period, balances and that the end balance is recorded', async () => {
    const statement = { period_start: '2026-02-05', period_end: '2026-03-05', start_minor: 100000, end_minor: 137500 }
    vi.mocked(api.upload).mockResolvedValueOnce({ ...previewBody, profile: 'barclays_pdf', statement, file_accounts: [], needs_account_choice: false })
    await show()
    const input = await screen.findByLabelText(/Yonder or Barclays CSV/)
    expect(input).toHaveAttribute('accept', expect.stringContaining('.pdf'))
    await userEvent.upload(input, new File(['%PDF-1.4'], 'statement.pdf', { type: 'application/pdf' }))
    expect(await screen.findByText(/5 Feb 2026/)).toBeInTheDocument()
    expect(screen.getByText(/£1,000.00/)).toBeInTheDocument()
    expect(screen.getByText(/£1,375.00/)).toBeInTheDocument()
    expect(screen.getByText(/recorded as the balance on 5 Mar 2026/)).toBeInTheDocument()
  })

  it('shows the warning about rows that may already exist from another kind of file', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce({
      ...previewBody, file_accounts: [], needs_account_choice: false,
      warnings: ['1 new row has the same date and amount as transactions already imported from a different kind of file. Check they are not the same payments before importing.'],
    })
    await show()
    await userEvent.upload(await screen.findByLabelText(/Yonder or Barclays CSV/), new File(['x'], 'a.csv', { type: 'text/csv' }))
    expect(await screen.findByText(/different kind of file/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /import 1 new/i })).toBeEnabled()
  })
})
