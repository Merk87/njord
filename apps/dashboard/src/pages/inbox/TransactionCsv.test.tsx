import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import type { Account } from '../../types'
import { TransactionCsv } from './TransactionCsv'

const accounts = [{ id: 1, institution: 'Barclays', name: 'Current', currency: 'GBP', status: 'active', type: 'current', kind: 'asset', owners: [] }] as unknown as Account[]
const previewBody = {
  file_sha256: 'x', profile: 'barclays', can_commit: true, counts: { new: 1, duplicate: 0, error: 0 },
  rows: [{ line: 2, status: 'new', posted_on: '2026-11-15', amount_minor: -1250, description: 'TESCO STORES', category: 'Groceries', message: '' }],
}
const show = () => render(<TransactionCsv accounts={accounts} onDone={() => {}} />)

beforeEach(() => vi.clearAllMocks())

describe('One file for one account (moved from Transactions)', () => {
  it('previews an uploaded file for the chosen account before importing anything', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(previewBody).mockResolvedValueOnce({ batch_id: 1, added: 1 })
    show()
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
    show()
    await userEvent.upload(screen.getByLabelText(/Yonder or Barclays CSV/), new File(['x'], 'b.csv'))
    expect(await screen.findByRole('button', { name: /import 0 new/i })).toBeDisabled()
    expect(screen.getByText('not a valid amount')).toBeInTheDocument()
  })

  it('says quietly when the file’s balances will not be recorded, and still lets it in', async () => {
    const note = 'Njord will not record balances from this file: this file has no balance column.'
    vi.mocked(api.upload).mockResolvedValueOnce({ ...previewBody, profile: 'format:3', warnings: [], balance_note: note })
    show()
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
    show()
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
    show()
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
    show()
    await userEvent.upload(await screen.findByLabelText(/Yonder or Barclays CSV/), new File(['x'], 'a.csv', { type: 'text/csv' }))
    expect(await screen.findByText(/different kind of file/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /import 1 new/i })).toBeEnabled()
  })
})
