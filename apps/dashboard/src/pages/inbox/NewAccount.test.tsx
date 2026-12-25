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

describe('A statement that could be either person’s, in step 2', () => {
  const accounts = [
    { id: 4, name: 'Alex Revolut', institution: 'Revolut', owners: [1] },
    { id: 5, name: 'Sam Revolut', institution: 'Revolut', owners: [2] },
  ]
  const usdKey = 'dec.pdf::Revolut USD'
  const gbp = { ...ready, key: 'dec.pdf::Revolut GBP', kind: 'Revolut statement', account_id: 4, account_name: 'Alex Revolut', choices: accounts }
  const usd = proposed({
    key: usdKey, kind: 'Revolut statement', choices: accounts, possible_account_ids: [4, 5], suggested_account_id: 5,
    proposal: { institution: 'Revolut', type: 'current', currency: 'USD', name: 'Revolut USD', ref: null },
  })
  const answered = { ...gbp, key: usdKey, account_id: 5, account_name: 'Sam Revolut' }
  const dec = new File(['%PDF-1.4'], 'dec.pdf', { type: 'application/pdf' })
  const other = new File(['%PDF-1.4'], pdf.name, { type: 'application/pdf' })
  const files = (...targets: object[]) => ({ files: [{ name: dec.name, error: null, targets }] })

  async function toStep2(...uploads: File[]) {
    renderAt(<CloseMonth />, '/inbox?step=1')
    for (const f of uploads) {
      const reads = vi.mocked(api.uploadMany).mock.calls.length
      await userEvent.upload(await screen.findByLabelText(/Statements/), f)
      await waitFor(() => expect(api.uploadMany).toHaveBeenCalledTimes(reads + 1))
      await screen.findByRole('button', { name: 'Check what is new' })
    }
    await userEvent.click(screen.getByRole('button', { name: 'Check what is new' }))
    return screen.findByRole('region', { name: /Check what is new/ })
  }

  it('shows the same title and buttons as the card', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce(files(usd))
    const check = await toStep2(dec)
    expect(within(check).getByText('Whose statement is this?')).toBeInTheDocument()
    expect(check).toHaveTextContent('Njord cannot tell from the file, so this part waits until you choose.')
    expect(check).not.toHaveTextContent('New account:')
    expect(within(check).getAllByRole('button', { name: /^Use / }).map((b) => b.textContent)).toEqual(['Use Sam RevolutSamLikely', 'Use Alex RevolutAlex'])
    expect(within(check).getByRole('button', { name: 'Create this account' })).toBeInTheDocument()
  })

  it('shows an error and no question', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce(files({ ...usd, possible_account_ids: [], suggested_account_id: null, error: 'Two files here are called the same.' }))
    const check = await toStep2(dec)
    expect(check).toHaveTextContent('Two files here are called the same.')
    expect(check).not.toHaveTextContent(/Whose statement|New account:|Which account/)
    expect(within(check).queryByRole('button', { name: /^Use |Create this account/ })).not.toBeInTheDocument()
    expect(within(check).queryByRole('combobox')).not.toBeInTheDocument()
  })

  it.each([
    ['the ready part first', [gbp, usd]],
    ['the question first', [usd, gbp]],
  ])('a file that was ticked is not imported while a part asks (%s)', async (_, targets) => {
    const ok = { name: pdf.name, error: null, targets: [ready] }
    vi.mocked(api.uploadMany)
      .mockResolvedValueOnce(files(gbp)) // ready, so it is ticked
      .mockResolvedValueOnce({ files: [...files(...targets).files, ok] }) // then a part of it asks
      .mockResolvedValueOnce({ files: [] }) // the import
    const check = await toStep2(dec, other)
    const box = within(check).getByRole('checkbox', { name: 'Import dec.pdf' })
    expect(box).toBeDisabled()
    expect(box).not.toBeChecked()
    await userEvent.click(screen.getByRole('button', { name: /^Import \d/ }))
    expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/commit', [other], { assignments: '{}' })
  })

  it('can be ticked once the question is answered', async () => {
    vi.mocked(api.uploadMany).mockResolvedValueOnce(files(gbp, usd)).mockResolvedValueOnce(files(gbp, answered))
    const check = await toStep2(dec)
    expect(within(check).getByRole('checkbox', { name: 'Import dec.pdf' })).toBeDisabled()
    await userEvent.click(within(check).getByRole('button', { name: /^Use Sam Revolut/ }))
    await waitFor(() => expect(within(check).getByRole('checkbox', { name: 'Import dec.pdf' })).toBeEnabled())
    expect(within(check).getByRole('checkbox', { name: 'Import dec.pdf' })).toBeChecked()
  })

  it('offers no answer in the demo, in either step', async () => {
    vi.mocked(isDemo).mockReturnValue(true)
    vi.mocked(api.uploadMany).mockResolvedValueOnce(files(usd))
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), dec)
    const card = await screen.findByRole('article', { name: 'dec.pdf' })
    const none = (where: HTMLElement) => {
      expect(where).toHaveTextContent('Whose statement is this?')
      expect(within(where).queryByRole('button', { name: /^Use |Create this account/ })).not.toBeInTheDocument()
    }
    none(card)
    await userEvent.click(screen.getByRole('button', { name: 'Check what is new' }))
    none(await screen.findByRole('region', { name: /Check what is new/ }))
  })
})

describe('A file with several parts says which part each question is about', () => {
  const two = [
    { id: 4, name: 'Alex Current', institution: 'Barclays', owners: [1] },
    { id: 5, name: 'Sam Current', institution: 'Barclays', owners: [2] },
  ]
  const part = (file: string, ref: string, extra = {}) => proposed({
    key: `${file}::${ref}`, file_account: ref, choices: two, possible_account_ids: [4, 5],
    proposal: { institution: 'Barclays', type: 'current', currency: 'GBP', name: 'Barclays account', ref: null }, ...extra,
  })
  const step2 = async () => {
    await userEvent.click(screen.getByRole('button', { name: 'Check what is new' }))
    const check = await screen.findByRole('region', { name: /Check what is new/ })
    return within(check).getAllByRole('listitem')
  }
  async function add(name: string, ...targets: object[]) {
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name, error: null, targets }] })
    renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), new File(['x'], name))
    return screen.findAllByRole('article', { name })
  }

  it('by the account wording, so each part is answered on its own', async () => {
    const parts = [part('both.csv', 'Current'), part('both.csv', 'Savings')]
    const cards = await add('both.csv', ...parts)
    const says = (where: HTMLElement[]) => {
      expect(where[0]).toHaveTextContent('Part of this file: Current')
      expect(where[0]).not.toHaveTextContent('Savings')
      expect(where[1]).toHaveTextContent('Part of this file: Savings')
      expect(within(where[1]).getByLabelText('It’s one I have (both.csv, Savings)')).toBeInTheDocument()
    }
    says(cards)
    const rows = await step2()
    says(rows)
    await userEvent.click(within(rows[1]).getByRole('button', { name: 'Create this account' }))
    const sheet = await screen.findByRole('dialog', { name: 'Create this account' })
    expect(sheet).toHaveTextContent('both.csv, Savings')
    await userEvent.click(within(sheet).getByRole('button', { name: 'Cancel' }))
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: [{ name: 'both.csv', error: null, targets: parts }] })
    await userEvent.click(within(rows[1]).getByRole('button', { name: /^Use Sam Current/ }))
    await waitFor(() => expect(api.uploadMany).toHaveBeenLastCalledWith('/inbox/preview', expect.any(Array), { assignments: JSON.stringify({ 'both.csv::Savings': 5 }) }))
  })

  it('by the currency, on new-account and whose cards alike, and still once answered', async () => {
    const cards = await add(
      'dec.pdf',
      part('dec.pdf', 'Revolut GBP', { kind: 'Revolut statement' }),
      part('dec.pdf', 'Revolut USD', { kind: 'Revolut statement', possible_account_ids: [] }),
      { ...ready, key: 'dec.pdf::Revolut EUR', file_account: 'Revolut EUR', account_name: 'Alex Euro' },
    )
    const says = (where: HTMLElement[]) => ['GBP', 'USD', 'EUR'].forEach((c, i) => expect(where[i]).toHaveTextContent(`Part of this file: Revolut ${c}`))
    says(cards)
    says(await step2())
  })

  it('says nothing about parts when the file has only one', async () => {
    const [card] = await add('one.csv', part('one.csv', 'Current'))
    expect(card).not.toHaveTextContent('Part of this file')
    expect(within(card).getByLabelText('It’s one I have (one.csv)')).toBeInTheDocument()
  })
})
