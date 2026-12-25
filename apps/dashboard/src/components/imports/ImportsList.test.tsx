import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import type { ImportRecord } from '../../types'
import { ImportsList } from './ImportsList'
import { UndoImport } from './UndoImport'

const rec = (batch_id: number, extra: Partial<ImportRecord> = {}): ImportRecord => ({
  batch_id, created_at: '2026-12-08T11:20:00', kind: 'Kite CSV', file_name: 'kite-transactions.csv', accounts: ['Sam Current'], period_start: '2026-11-01', period_end: '2026-11-30', transactions: 84, balances: 29, undone_at: null, format: true, ...extra,
})
const imports = [
  rec(12),
  rec(11, { created_at: '2026-11-08T19:05:00', period_start: '2026-10-01', period_end: '2026-10-31', transactions: 77, balances: 27 }),
  rec(10, { created_at: '2026-10-06T08:47:00', kind: 'Kite statement', file_name: null, accounts: ['Sam Current'], period_start: '2026-09-01', period_end: '2026-09-30', transactions: 80, balances: 1, format: false }),
]

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockResolvedValue(imports)
})
afterEach(() => vi.unstubAllEnvs())

const show = (onChanged = vi.fn()) => {
  render(<ImportsList accountId={3} accountName="Sam Current" onChanged={onChanged} />)
  return onChanged
}

describe('ImportsList', () => {
  it('lists an account’s imports newest first, with what each added', async () => {
    show()
    const card = await screen.findByRole('region', { name: /Imports/ })
    expect(api.get).toHaveBeenCalledWith('/accounts/3/imports')
    const rows = within(card).getAllByRole('listitem')
    expect(rows).toHaveLength(3)
    expect(rows[0]).toHaveTextContent('8 December 2026, 11:20')
    expect(rows[0]).toHaveTextContent('1 to 30 November')
    expect(rows[0]).toHaveTextContent('kite-transactions.csv · Kite CSV')
    expect(rows[2]).not.toHaveTextContent('null')
    expect(rows[0]).toHaveTextContent('84 payments, 29 balances')
    expect(rows[1]).toHaveTextContent('8 November 2026, 19:05')
    expect(rows[1]).toHaveTextContent('77 payments, 27 balances')
    expect(rows[2]).toHaveTextContent('Kite statement')
    expect(rows[2]).toHaveTextContent('80 payments, 1 balance')
    expect(within(card).getAllByRole('button', { name: /^Undo/ })).toHaveLength(3)
  })

  it('undoes one after confirming, then reloads the list', async () => {
    const onChanged = show()
    vi.mocked(api.delete).mockResolvedValueOnce({ transactions: 84, balances: 29 })
    await userEvent.click((await screen.findAllByRole('button', { name: /^Undo/ }))[0])
    const dialog = await screen.findByRole('dialog', { name: 'Undo this import?' })
    expect(dialog).toHaveTextContent('The 84 payments and 29 balances it added are removed. Map the columns again afterwards if they were wrong.')
    expect(dialog).toHaveTextContent('kite-transactions.csv')
    expect(dialog).toHaveTextContent('Kite CSV')
    expect(dialog).toHaveTextContent('1 to 30 November')
    expect(dialog).toHaveTextContent('Sam Current')
    expect(api.delete).not.toHaveBeenCalled()
    vi.mocked(api.get).mockResolvedValue([rec(12, { undone_at: '2026-12-08T11:42:00' }), imports[1], imports[2]])
    await userEvent.click(within(dialog).getByRole('button', { name: 'Undo import' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/imports/12'))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(onChanged).toHaveBeenCalled()
    expect(await screen.findByText('Import undone.')).toBeInTheDocument()
    expect(screen.getByText(/84 payments and 29 balances removed/)).toBeInTheDocument()
    const rows = screen.getAllByRole('listitem')
    expect(rows[0]).toHaveTextContent('Undone 8 Dec, 11:42')
    expect(within(rows[0]).queryByRole('button')).not.toBeInTheDocument()
    expect(rows[0]).toHaveTextContent('Removed: 84 payments, 29 balances')
    expect(within(rows[1]).getByRole('button', { name: /^Undo/ })).toBeInTheDocument()
  })

  it('says to map the columns again only for an import read through a saved format', async () => {
    show()
    const undo = await screen.findAllByRole('button', { name: /^Undo/ })
    await userEvent.click(undo[2]) // a statement: no columns were mapped
    let dialog = await screen.findByRole('dialog', { name: 'Undo this import?' })
    expect(dialog).toHaveTextContent('The 80 payments and 1 balance it added are removed.')
    expect(dialog).not.toHaveTextContent(/columns/)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await userEvent.click(undo[0]) // a CSV read through Kite's saved columns
    dialog = await screen.findByRole('dialog', { name: 'Undo this import?' })
    expect(dialog).toHaveTextContent('Map the columns again afterwards if they were wrong.')
  })

  it('says which accounts a balances file touched, in the row and in the confirm', async () => {
    const three = ['Joint Savings', 'Kite Card', 'Sam Current']
    vi.mocked(api.get).mockResolvedValue([rec(30, { kind: 'Balances CSV', file_name: 'balances.csv', transactions: 0, balances: 9, accounts: three }), imports[1]])
    show()
    const rows = await screen.findAllByRole('listitem')
    expect(rows[0]).toHaveTextContent('Balances for Joint Savings, Kite Card and Sam Current')
    expect(rows[1]).not.toHaveTextContent('Balances for')
    await userEvent.click(within(rows[0]).getByRole('button', { name: /^Undo/ }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('It added to 3 accounts: Joint Savings, Kite Card and Sam Current. Undoing removes them from all three.')
    expect(dialog).toHaveTextContent('The 9 balances it added are removed.')
  })

  it('says both, never "all two", for an import into two accounts', async () => {
    vi.mocked(api.get).mockResolvedValue([rec(31, { kind: 'Balances CSV', accounts: ['Joint Savings', 'Sam Current'] })])
    show()
    await userEvent.click(await screen.findByRole('button', { name: /^Undo/ }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('It added to 2 accounts: Joint Savings and Sam Current. Undoing removes them from both.')
    expect(dialog).not.toHaveTextContent('all two')
  })

  it('says nothing about accounts for an import into one', async () => {
    show()
    await userEvent.click((await screen.findAllByRole('button', { name: /^Undo/ }))[0])
    const dialog = await screen.findByRole('dialog')
    expect(dialog).not.toHaveTextContent('It added to')
    expect(screen.getAllByRole('listitem')[0]).not.toHaveTextContent('Balances for')
  })

  it('leaves everything as it was on Cancel', async () => {
    const onChanged = show()
    await userEvent.click((await screen.findAllByRole('button', { name: /^Undo/ }))[1])
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('The 77 payments and 27 balances it added are removed.')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(api.delete).not.toHaveBeenCalled()
    expect(onChanged).not.toHaveBeenCalled()
    expect(screen.queryByText('Import undone.')).not.toBeInTheDocument()
  })

  it('says so when the server says it was already undone', async () => {
    show()
    vi.mocked(api.delete).mockRejectedValueOnce(new ApiError(409, 'This import was already undone'))
    await userEvent.click((await screen.findAllByRole('button', { name: /^Undo/ }))[0])
    await userEvent.click(await screen.findByRole('button', { name: 'Undo import' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This import was already undone')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('shows an undone import faded with when, and no Undo button', async () => {
    vi.mocked(api.get).mockResolvedValue([rec(12, { undone_at: '2026-12-08T11:42:00' })])
    show()
    const row = (await screen.findAllByRole('listitem'))[0]
    expect(row).toHaveTextContent('Undone 8 Dec, 11:42')
    expect(row).toHaveTextContent('Removed: 84 payments, 29 balances')
    expect(within(row).queryByRole('button')).not.toBeInTheDocument()
    expect(screen.queryByText('Import undone.')).not.toBeInTheDocument()
  })

  it('shows nothing when the account has no imports, and no Undo in the demo', async () => {
    vi.mocked(api.get).mockResolvedValueOnce([])
    const { unmount } = render(<ImportsList accountId={3} accountName="Sam Current" />)
    await waitFor(() => expect(api.get).toHaveBeenCalled())
    expect(screen.queryByRole('region', { name: /Imports/ })).not.toBeInTheDocument()
    unmount()
    vi.stubEnv('VITE_DEMO', '1')
    render(<ImportsList accountId={3} accountName="Sam Current" />)
    expect(await screen.findAllByRole('listitem')).toHaveLength(3)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})

describe('UndoImport', () => {
  it('names one payment and one balance in the singular', () => {
    render(<UndoImport batchId={5} transactions={1} balances={1} onDone={vi.fn()} onCancel={vi.fn()} />)
    expect(screen.getByRole('dialog')).toHaveTextContent('The 1 payment and 1 balance it added are removed.')
    expect(screen.getByRole('button', { name: 'Undo import' })).toHaveClass('bg-danger')
  })

  it('leaves balances out when there were none, and reports what was removed', async () => {
    const onDone = vi.fn()
    vi.mocked(api.delete).mockResolvedValueOnce({ transactions: 38, balances: 0 })
    render(<UndoImport batchId={5} transactions={38} balances={0} fileName="nov.pdf" onDone={onDone} onCancel={vi.fn()} />)
    expect(screen.getByRole('dialog')).toHaveTextContent('The 38 payments it added are removed.')
    expect(screen.getByRole('dialog')).toHaveTextContent('nov.pdf')
    await userEvent.click(screen.getByRole('button', { name: 'Undo import' }))
    await waitFor(() => expect(onDone).toHaveBeenCalledWith({ transactions: 38, balances: 0 }))
  })
})
