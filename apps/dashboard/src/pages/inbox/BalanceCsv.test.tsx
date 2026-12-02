import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ImportPreview } from '../../types'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn() } }
})
import { api } from '../../api/client'
import { BalanceCsv as Imports } from './BalanceCsv'

const row = (over: Partial<ImportPreview['rows'][number]>) => ({
  line: 2, account_name: 'Current', as_of: '2026-01-31', amount_minor: 10000, currency: 'GBP',
  status: 'new' as const, message: '', account_id: 1, ...over,
})
const clean: ImportPreview = { file_sha256: 'x', can_commit: true, rows: [row({}), row({ line: 3, status: 'unchanged', message: 'already recorded' })] }
const dirty: ImportPreview = {
  file_sha256: 'y', can_commit: false,
  rows: [row({}), row({ line: 3, account_name: 'Nope', as_of: null, amount_minor: null, currency: null, status: 'error', message: 'unknown account', account_id: null }),
    row({ line: 4, status: 'conflict', message: 'a different amount is already recorded' })],
}
const file = () => new File(['account,as_of,amount\n'], 'snaps.csv', { type: 'text/csv' })

beforeEach(() => vi.clearAllMocks())

describe('Imports', () => {
  it('previews every row with its status before anything is saved', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(dirty)
    render(<Imports />)
    await userEvent.upload(screen.getByLabelText(/csv file/i), file())
    expect(await screen.findByText('unknown account')).toBeInTheDocument()
    expect(screen.getAllByRole('row')).toHaveLength(dirty.rows.length + 1)
    expect(screen.getAllByText('£100.00', { selector: 'tbody td' })).toHaveLength(2) // the new and the conflicting row
    expect(api.upload).toHaveBeenCalledWith('/imports/snapshots/preview', expect.any(File))
  })

  it('cannot commit while any row has an error or conflict', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(dirty)
    render(<Imports />)
    await userEvent.upload(screen.getByLabelText(/csv file/i), file())
    await screen.findByText('unknown account')
    expect(screen.getByRole('button', { name: /import/i })).toBeDisabled()
    expect(screen.getByText(/fix the highlighted rows/i)).toBeInTheDocument()
  })

  it('commits a clean file and reports what happened', async () => {
    vi.mocked(api.upload).mockResolvedValueOnce(clean).mockResolvedValueOnce({ batch_id: 3, row_count: 2 })
    render(<Imports />)
    await userEvent.upload(screen.getByLabelText(/csv file/i), file())
    const button = await screen.findByRole('button', { name: /import/i })
    expect(button).toBeEnabled()
    await userEvent.click(button)
    await waitFor(() => expect(api.upload).toHaveBeenLastCalledWith('/imports/snapshots/commit', expect.any(File)))
    expect(await screen.findByRole('status')).toHaveTextContent(/imported/i)
  })

  it('shows a format error from the server (for example a wrong header)', async () => {
    const { ApiError } = await import('../../api/client')
    vi.mocked(api.upload).mockRejectedValueOnce(new ApiError(422, 'header must include account, as_of and amount'))
    render(<Imports />)
    await userEvent.upload(screen.getByLabelText(/csv file/i), file())
    expect(await screen.findByRole('alert')).toHaveTextContent(/header must include/)
  })
})
