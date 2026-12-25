import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import type { InboxFile, InboxTarget } from '../../types'
import CloseMonth from './CloseMonth'
import { forgetStatements } from './store'

// The file cards in the Inbox's step 1: the same states as the start page, with plain buttons.
const choices = [
  { id: 3, name: 'Joint Bills', institution: 'Northbank', owners: [1, 2], last4: '2290' },
  { id: 7, name: 'Alex Current', institution: 'Northbank', owners: [1], last4: '4471' },
  { id: 8, name: 'Sam Current', institution: 'Kite', owners: [2], last4: null },
]
const summary = { new: 41, duplicate: 0, warnings: [], can_commit: true, period_start: '2026-11-01', period_end: '2026-11-30' }
const target = (extra: Partial<InboxTarget> = {}): InboxTarget => ({ key: 'x.pdf::1', kind: 'Northbank statement', file_account: null, account_id: 3, account_name: 'Joint Bills', choices, summary, error: null, ...extra })
const proposed = target({
  key: 'Statement_5678_Nov.pdf::1', account_id: null, account_name: null, summary: {},
  proposal: { institution: 'Northbank', type: 'current', currency: 'GBP', name: 'Northbank ••5678', ref: null },
})
const status = { month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null, accounts: [], balances_missing: 0, statements_missing: 0, payees_need_category: 0, done: 0, total: 0 }
const answers: Record<string, unknown> = { '/meta': metaFixture, '/members': membersFixture, '/accounts': [], '/close/status': status }
const read = (...files: InboxFile[]) => vi.mocked(api.uploadMany).mockResolvedValueOnce({ files })
const add = async (...names: string[]) => userEvent.upload(await screen.findByLabelText(/Statements/), names.map((n) => new File(['x'], n, { type: n.endsWith('.csv') ? 'text/csv' : 'application/pdf' })))

beforeEach(() => {
  vi.clearAllMocks()
  forgetStatements()
  localStorage.clear()
  sessionStorage.clear()
  vi.mocked(api.get).mockImplementation(async (path: string) => answers[path.split('?')[0]] as never)
})

describe('Step 1 file cards', () => {
  it('"It’s one I have" lists the accounts with the last digits and owners, and shows the owners’ marks once one is chosen', async () => {
    read({ name: 'Statement_5678_Nov.pdf', error: null, targets: [proposed] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await add('Statement_5678_Nov.pdf')
    const pick = await screen.findByLabelText(/one I have/)
    expect(within(pick).getAllByRole('option').map((o) => o.textContent)).toEqual(['It’s one I have', 'Joint Bills ••2290 · A S', 'Alex Current ••4471 · A', 'Sam Current · S'])
    vi.mocked(api.uploadMany).mockImplementationOnce(() => new Promise(() => {})) // the re-read stays out
    await userEvent.selectOptions(pick, '3')
    expect(screen.getByText(/Alex and Sam · ••2290/)).toBeInTheDocument()
  })

  it('an unknown CSV says so in its card; the plain button is in the Inbox', async () => {
    read({ name: 'harbour.csv', error: null, targets: [], format_needed: { header: ['Date', 'Amount'], mapping: {} as never, check: [], unplaced: [], banks: [] } })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await add('harbour.csv')
    const card = (await screen.findByText('A CSV Njord does not know yet')).closest('article') as HTMLElement
    expect(within(card).getByRole('button', { name: 'Show Njord the columns' }).className).toContain('bg-surface')
    expect(within(card).getByText('Needs you')).toBeInTheDocument()
  })

  it('a shared header asks which bank, and the choice goes with the files', async () => {
    read({ name: 'transactions.csv', error: null, targets: [], format_needed: { header: ['Date'], mapping: {} as never, check: [], unplaced: [], banks: [{ id: 3, bank: 'Harbour' }, { id: 4, bank: 'Kite' }] } })
    read({ name: 'transactions.csv', error: null, targets: [target({ summary: { ...summary, read_as: 'Harbour' } })] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await add('transactions.csv')
    await userEvent.click(await screen.findByRole('button', { name: 'Harbour' }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: '{}', formats: JSON.stringify({ 'transactions.csv': 3 }) }))
    expect(await screen.findByText('Read as a Harbour CSV')).toBeInTheDocument()
  })

  it('an unreadable PDF is left out with the way forward', async () => {
    read({ name: 'kite.pdf', error: 'this PDF is not a statement Njord knows', targets: [] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await add('kite.pdf')
    const card = (await screen.findByText(/not a statement Njord knows/)).closest('article') as HTMLElement
    expect(card).toHaveTextContent('Download the CSV from your bank instead')
    expect(within(card).getByText('Left out')).toBeInTheDocument()
  })

  it('a file that looks like a copy needs the person, who can wave it through', async () => {
    read({ name: 'copy.csv', error: null, targets: [target({ summary: { ...summary, warnings: ['19 new rows look like ones already in.'] } })] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await add('copy.csv')
    const card = (await screen.findByText(/look like ones already in/)).closest('article') as HTMLElement
    expect(within(card).getByText('Needs you')).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Import Joint Bills anyway' }))
    expect(within(card).getByText('Ready')).toBeInTheDocument()
  })
})
