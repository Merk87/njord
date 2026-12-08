import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import type { LearnedFormat } from '../../types'
import { ImportFormats } from './ImportFormats'

const harbour: LearnedFormat = { id: 3, bank: 'Harbour', header: ['Date', 'Type', 'Description', 'Paid out', 'Paid in', 'Balance'], created_at: '2026-12-08T10:00:00', used: { files: 2, accounts: ['Joint Savings'] } }
const kite: LearnedFormat = { id: 4, bank: 'Kite', header: ['Date', 'Narrative', 'Value', 'Type', 'Balance'], created_at: '2026-12-08T10:00:00', used: { files: 3, accounts: ['Sam Current', 'Alex Current'] } }
const unused: LearnedFormat = { id: 5, bank: 'Kite', header: ['Date', 'Payee', 'Reference', 'Amount'], created_at: '2026-12-08T10:00:00', used: { files: 0, accounts: [] } }

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockResolvedValue([harbour, kite, unused])
})
afterEach(() => vi.unstubAllEnvs())

describe('Settings › Import formats', () => {
  it('lists the banks Njord has learned, with their columns and what they were used for', async () => {
    render(<ImportFormats />)
    expect(await screen.findByText('Banks whose CSV Njord has learned')).toBeInTheDocument()
    expect(api.get).toHaveBeenCalledWith('/imports/formats')
    const rows = screen.getAllByRole('listitem')
    expect(within(rows[0]).getByText('Harbour')).toBeInTheDocument()
    expect(within(rows[0]).getByText(/6 columns/)).toBeInTheDocument()
    expect(within(rows[0]).getByText(/added 8 December 2026/)).toBeInTheDocument()
    expect(within(rows[0]).getByText('Used for 2 files, into Joint Savings')).toBeInTheDocument()
    ;['Date', 'Type', 'Description', 'Paid out', 'Paid in', 'Balance'].forEach((c) => expect(within(rows[0]).getByText(c)).toBeInTheDocument())
    expect(within(rows[1]).getByText('Used for 3 files, into Sam Current and Alex Current')).toBeInTheDocument()
    expect(within(rows[2]).getByText('Not used yet')).toBeInTheDocument()
  })

  it('names the readers that need nothing here', async () => {
    render(<ImportFormats />)
    expect(await screen.findByText('Barclays PDFs and CSVs, Revolut PDFs and Yonder CSVs are read without anything here, so they are not listed.')).toBeInTheDocument()
  })

  it('lists formats and deletes one after confirming, in the row', async () => {
    vi.mocked(api.delete).mockResolvedValue(undefined)
    render(<ImportFormats />)
    await screen.findByText('Harbour')
    const row = screen.getAllByRole('listitem')[0]
    await userEvent.click(within(row).getByRole('button', { name: 'Delete how Njord reads Harbour’s CSV' }))
    expect(api.delete).not.toHaveBeenCalled()
    expect(within(row).getByText('Delete how Njord reads Harbour’s CSV?')).toBeInTheDocument()
    expect(within(row).getByText('Payments already imported stay. The next Harbour file with these columns asks for its columns again.')).toBeInTheDocument()
    vi.mocked(api.get).mockResolvedValue([kite, unused])
    await userEvent.click(within(row).getByRole('button', { name: 'Delete' }))
    expect(api.delete).toHaveBeenCalledWith('/imports/formats/3')
    await waitFor(() => expect(screen.queryByText('Harbour')).not.toBeInTheDocument())
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
  })

  it('keeps the format when you cancel', async () => {
    render(<ImportFormats />)
    await screen.findByText('Harbour')
    const row = screen.getAllByRole('listitem')[0]
    await userEvent.click(within(row).getByRole('button', { name: 'Delete how Njord reads Harbour’s CSV' }))
    await userEvent.click(within(row).getByRole('button', { name: 'Cancel' }))
    expect(api.delete).not.toHaveBeenCalled()
    expect(within(row).queryByText('Delete how Njord reads Harbour’s CSV?')).not.toBeInTheDocument()
  })

  it('says why a delete failed and keeps the row', async () => {
    vi.mocked(api.delete).mockRejectedValue(new ApiError(404, 'Unknown format'))
    render(<ImportFormats />)
    await screen.findByText('Harbour')
    const row = screen.getAllByRole('listitem')[0]
    await userEvent.click(within(row).getByRole('button', { name: 'Delete how Njord reads Harbour’s CSV' }))
    await userEvent.click(within(row).getByRole('button', { name: 'Delete' }))
    expect(await within(row).findByRole('alert')).toHaveTextContent('Unknown format')
  })

  it('says none yet when nothing is learned', async () => {
    vi.mocked(api.get).mockResolvedValue([])
    render(<ImportFormats />)
    expect(await screen.findByText('None yet. When you show Njord the columns of a bank’s CSV, it remembers them here.')).toBeInTheDocument()
    expect(screen.getByText(/are read without anything here/)).toBeInTheDocument()
  })

  it('says when the list cannot be loaded', async () => {
    vi.mocked(api.get).mockRejectedValue(new ApiError(500, 'Request failed (500)'))
    render(<ImportFormats />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Request failed (500)')
  })

  it('is explanatory text only in the demo, with no calls', async () => {
    vi.stubEnv('VITE_DEMO', '1')
    render(<ImportFormats />)
    expect(screen.getByText(/Show Njord the columns of any bank’s CSV in the Inbox/)).toBeInTheDocument()
    expect(screen.getByText('This is a demo: nothing is saved.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Delete/ })).not.toBeInTheDocument()
    expect(api.get).not.toHaveBeenCalled()
  })
})
