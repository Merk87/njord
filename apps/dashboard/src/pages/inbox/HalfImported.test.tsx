// A file with several parts, only some of them imported. Synthetic data only.
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { membersFixture, metaFixture, overviewFixture } from '../../test-fixtures'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import StartPage from '../start/StartPage'
import CloseMonth from './CloseMonth'
import { forgetStatements } from './store'

const choices = [
  { id: 4, name: 'Alex Revolut', institution: 'Revolut', owners: [1] },
  { id: 5, name: 'Sam Revolut', institution: 'Revolut', owners: [2] },
]
const summary = { new: 2, duplicate: 0, error: 0, warnings: [], can_commit: true, period_start: '2026-12-01', period_end: '2026-12-31', balances_new: 0 }
const part = (currency: string, extra: object = {}) => ({
  key: `dec.pdf::Revolut ${currency}`, kind: 'Revolut statement', file_account: `Revolut ${currency}`, account_id: 5, account_name: 'Sam Revolut',
  matched_by: 'balance', choices, possible_account_ids: [], summary, error: null, ...extra,
})
const asks = { account_id: null, account_name: null, matched_by: null, possible_account_ids: [4, 5], summary: {} }
const result = (status: string, batch: number | null = null) => ({ result: { status, batch_id: batch, added: batch ? 2 : 0, message: status === 'needs account' ? 'choose which account this is' : '', balances: 0 } })
const file = (...targets: object[]) => ({ files: [{ name: 'dec.pdf', error: null, targets }] })
const pdf = (content = '%PDF-1.4') => new File([content], 'dec.pdf', { type: 'application/pdf' })
const call = vi.mocked(api.uploadMany)
const reply = (v: object) => call.mockResolvedValueOnce(v as never)
const drop = async (f = pdf()) => userEvent.upload(await screen.findByLabelText(/Statements/), f)
const click = async (name: RegExp) => userEvent.click(await screen.findByRole('button', { name }))
const sent = (path: string) => call.mock.calls.filter((c) => c[0] === path).map((c) => c[2] as Record<string, string>)
const status = { month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null, accounts: [], balances_missing: 0, statements_missing: 0, payees_need_category: 0, done: 0, total: 0 }

beforeEach(() => {
  vi.resetAllMocks()
  forgetStatements()
  localStorage.clear()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const p = path.split('?')[0]
    return ({ '/meta': metaFixture, '/members': membersFixture, '/accounts': [], '/checkin': [], '/reports/overview': overviewFixture, '/close/status': status } as Record<string, unknown>)[p] as never
  })
  vi.mocked(api.delete).mockResolvedValue({ transactions: 2, balances: 0, accounts: [] } as never)
})

// Start page: the pounds went in, the euros still ask whose they are.
const halfImported = async () => {
  reply(file(part('GBP'), part('EUR')))
  renderAt(<StartPage />, '/start')
  await drop()
  reply(file(part('GBP', result('imported', 1)), part('EUR', { ...asks, ...result('needs account') })))
  await click(/^Import 1 file/)
  await screen.findByText('Whose statement is this?')
}
const undoFirst = async () => {
  await userEvent.click((await screen.findAllByRole('button', { name: 'Undo dec.pdf' }))[0])
  await click(/^Undo import$/)
  await screen.findByText(/Add the file again to import it/)
}

describe('a file with only some of its parts imported', () => {
  it('asks again for the part that needs an account, and imports only that part', async () => {
    await halfImported()
    expect(screen.getByRole('button', { name: 'Undo dec.pdf' })).toBeInTheDocument()
    // Taking the file off the screen would take the imported part's Undo with it.
    expect(screen.queryByRole('button', { name: 'Remove dec.pdf' })).toBeNull()

    // The server reads the whole file again; what it says of the imported part does not count.
    reply(file(part('GBP', asks), part('EUR', { matched_by: null })))
    await click(/^Use Sam Revolut/)
    await click(/^Import 1 file/)
    expect(screen.getByRole('button', { name: 'Undo dec.pdf' })).toBeInTheDocument()
    const [, commit] = sent('/inbox/commit')
    expect(JSON.parse(commit.assignments)).toEqual({ 'dec.pdf::Revolut EUR': 5 })
    expect(JSON.parse(commit.skip)).toEqual(['dec.pdf::Revolut GBP'])
  })

  it('shows both parts imported once the second one is', async () => {
    await halfImported()
    reply(file(part('GBP', asks), part('EUR', { matched_by: null })))
    await click(/^Use Sam Revolut/)
    reply(file(part('EUR', result('imported', 2)))) // the skipped part is not in the answer
    await click(/^Import 1 file/)
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Undo dec.pdf' })).toHaveLength(2))
    expect(screen.getByText(/^4 transactions added/)).toBeInTheDocument()
  })

  it('never brings back a part undone on purpose when the other one is answered', async () => {
    await halfImported()
    await undoFirst()
    reply(file(part('GBP'), part('EUR', { matched_by: null })))
    await click(/^Use Sam Revolut/)
    expect(await screen.findByText(/Add the file again to import it/)).toBeInTheDocument()
    await click(/^Import 1 file/)
    expect(JSON.parse(sent('/inbox/commit')[1].skip)).toEqual(['dec.pdf::Revolut GBP'])
  })

  it('takes the file again after undoing one part, and offers only that part', async () => {
    reply(file(part('GBP'), part('EUR')))
    renderAt(<StartPage />, '/start')
    await drop()
    reply(file(part('GBP', result('imported', 1)), part('EUR', result('imported', 2))))
    await click(/^Import 1 file/)
    await undoFirst()
    reply(file(part('GBP'), part('EUR', asks)))
    await drop()
    await click(/^Import 1 file/)
    expect(screen.queryByText(/already imported/)).toBeNull()
    expect(screen.getAllByRole('button', { name: 'Undo dec.pdf' })).toHaveLength(1)
    const [, commit] = sent('/inbox/commit')
    expect(JSON.parse(commit.assignments)).toEqual({ 'dec.pdf::Revolut GBP': 5 })
    expect(JSON.parse(commit.skip)).toEqual(['dec.pdf::Revolut EUR'])
  })

  it('still refuses a different file with the name of one that is partly in', async () => {
    await halfImported()
    await drop(pdf('%PDF-1.5'))
    expect(await screen.findByText(/dec\.pdf is already imported/)).toBeInTheDocument()
    expect(sent('/inbox/preview')).toHaveLength(1)
  })

  it('asks in step 2 of the Inbox too, for a part that would be a new account', async () => {
    const usd = part('USD', { ...asks, possible_account_ids: [], proposal: { institution: 'Revolut', type: 'current', currency: 'USD', name: 'Revolut USD', ref: null } })
    reply(file(part('GBP'), usd))
    renderAt(<CloseMonth />, '/inbox?step=1')
    await drop()
    await click(/Check what is new/)
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Import dec.pdf' }))
    reply(file(part('GBP', result('imported', 1)), { ...usd, ...result('needs account') }))
    await click(/^Import 2 transactions/)
    const step = await screen.findByRole('region', { name: /Check what is new/ })
    expect(await within(step).findByText('Imported')).toBeInTheDocument()
    expect(within(step).getByRole('button', { name: /Create this account/ })).toBeInTheDocument()
  })
})
