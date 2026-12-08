import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
vi.mock('../../demo/mode', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../demo/mode')>()
  return { ...actual, isDemo: vi.fn(() => false) }
})
import { api } from '../../api/client'
import { isDemo } from '../../demo/mode'
import CloseMonth from './CloseMonth'
import { forgetStatements } from './store'

const key = 'Statement_5678_Nov.pdf::20-00-00 12345678'
const proposal = { institution: 'Northbank', type: 'current', currency: 'GBP', name: 'Northbank ••5678', ref: '20-00-00 12345678' }
const choices = [
  { id: 3, name: 'Joint Bills', institution: 'Northbank' },
  { id: 7, name: 'Alex Current', institution: 'Northbank' },
  { id: 8, name: 'Sam Current', institution: 'Kite' },
]
const summary = { new: 41, duplicate: 0, error: 0, warnings: [], can_commit: true, period_start: '2026-11-01', period_end: '2026-11-30', end_minor: 187890, currency: 'GBP', matches: true }
const proposed = (extra = {}) => ({
  key, kind: 'Northbank statement', file_account: '20-00-00 12345678', account_id: null, account_name: null,
  proposal, suggested_account_id: null, choices, summary: {}, error: null, ...extra,
})
const ready = { ...proposed(), account_id: 12, account_name: 'Northbank ••5678', proposal: null, summary }
const status = { month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null, accounts: [], balances_missing: 0, statements_missing: 0, payees_need_category: 0, done: 0, total: 0 }
const pdf = new File(['%PDF-1.4'], 'Statement_5678_Nov.pdf', { type: 'application/pdf' })
const created = { id: 12, name: 'Northbank ••5678', institution: 'Northbank', type: 'current', currency: 'GBP', status: 'active', owners: [] }

async function addTheFile() {
  renderAt(<CloseMonth />, '/inbox?step=1')
  await userEvent.upload(await screen.findByLabelText(/Statements/), pdf)
  return screen.findByText(/New account: Northbank ••5678/)
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(isDemo).mockReturnValue(false)
  forgetStatements()
  localStorage.clear()
  sessionStorage.clear()
  const answers: Record<string, unknown> = { '/meta': metaFixture, '/members': membersFixture, '/accounts': [], '/close/status': status }
  vi.mocked(api.get).mockImplementation(async (path: string) => answers[path.split('?')[0]] as never)
})

describe('A statement that matches no account', () => {
  it('shows the proposal and both ways to answer it', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [proposed()] }] })
    const line = await addTheFile()
    expect(line).toHaveTextContent('New account: Northbank ••5678 · GBP · Current account')
    expect(screen.getByRole('button', { name: 'Create this account' })).toBeInTheDocument()
    const pick = screen.getByLabelText(/one I have/)
    // That bank's accounts come first, then the others.
    expect(within(pick).getAllByRole('group').map((g) => g.getAttribute('label'))).toEqual(['Northbank', 'Other banks'])
    expect(within(pick).getAllByRole('option').map((o) => o.textContent)).toEqual(['It’s one I have', 'Joint Bills', 'Alex Current', 'Sam Current'])
  })

  it('preselects the suggested account', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [proposed({ suggested_account_id: 7 })] }] })
    await addTheFile()
    expect(screen.getByLabelText(/one I have/)).toHaveValue('7')
  })

  it('assigns the suggested account when you accept it, and any other the moment you pick it', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [proposed({ suggested_account_id: 7 })] }] })
      .mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [{ ...ready, account_id: 7, account_name: 'Alex Current' }] }] })
    await addTheFile()
    await userEvent.click(screen.getByRole('button', { name: 'Use Alex Current' }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: JSON.stringify({ [key]: 7 }) }))
  })

  it('assigns the account you pick from the list', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [proposed()] }] })
      .mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [{ ...ready, account_id: 8, account_name: 'Sam Current' }] }] })
    await addTheFile()
    await userEvent.selectOptions(screen.getByLabelText(/one I have/), '8')
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: JSON.stringify({ [key]: 8 }) }))
    expect(await screen.findByText('Sam Current')).toBeInTheDocument()
  })

  it('creates the account with everyone sharing equally by default and previews again with it assigned', async () => {
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [proposed()] }] })
      .mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [ready] }] })
    vi.mocked(api.post).mockResolvedValueOnce(created)
    await addTheFile()
    await userEvent.click(screen.getByRole('button', { name: 'Create this account' }))
    const sheet = await screen.findByRole('dialog', { name: 'Create this account' })
    await userEvent.click(within(sheet).getByRole('button', { name: 'Create' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/inbox/accounts', {
      name: 'Northbank ••5678', type: 'current', currency: 'GBP', institution: 'Northbank', ref: '20-00-00 12345678',
      owners: [{ member_id: 1, share_bp: 5000 }, { member_id: 2, share_bp: 5000 }],
    }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: JSON.stringify({ [key]: 12 }) }))
    expect(await screen.findByText('Northbank ••5678', { selector: 'p' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Create this account' })).not.toBeInTheDocument()
  })

  it('shows the 409 message in the sheet and previews nothing more', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [proposed()] }] })
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(409, 'Northbank already has an account called Northbank ••5678'))
    await addTheFile()
    await userEvent.click(screen.getByRole('button', { name: 'Create this account' }))
    const sheet = await screen.findByRole('dialog', { name: 'Create this account' })
    await userEvent.click(within(sheet).getByRole('button', { name: 'Create' }))
    expect(await within(sheet).findByRole('alert')).toHaveTextContent('Northbank already has an account called Northbank ••5678')
    expect(api.uploadMany).toHaveBeenCalledTimes(1)
  })

  it('offers no way to create an account in the demo, only the proposal', async () => {
    vi.mocked(isDemo).mockReturnValue(true)
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name: pdf.name, error: null, targets: [proposed()] }] })
    await addTheFile()
    expect(screen.queryByRole('button', { name: 'Create this account' })).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/one I have/)).not.toBeInTheDocument()
  })
})
