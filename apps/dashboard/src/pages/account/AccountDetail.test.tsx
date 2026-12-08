import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { membersFixture, metaFixture, overviewFixture } from '../../test-fixtures'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import AccountDetail, { tabsFor } from './AccountDetail'

const both = [{ member_id: 1, member_name: 'Alex', share_bp: 5000 }, { member_id: 2, member_name: 'Sam', share_bp: 5000 }]
const acct = (id: number, name: string, type: string, extra = {}) => ({
  id, institution_id: 1, institution: 'Northbank', name, type, kind: type === 'mortgage' ? 'liability' : 'asset', currency: 'GBP', status: 'active', liquid: type === 'current', closed_on: null, owners: both, ...extra,
})
const accounts = [acct(1, 'Joint Bills', 'current'), acct(7, 'Home loan', 'mortgage'), acct(20, 'ACME shares', 'investment', { currency: 'USD' }), acct(30, 'Alex Pension', 'pension', { owners: [both[0]] }), acct(40, 'Joint Savings', 'savings')]
const row = (id: number, name: string, extra = {}) => ({ account_id: id, name, institution: 'Northbank', type: 'current', kind: 'asset', currency: 'GBP', native_balance: 136_562, gbp_balance: 136_562, last_as_of: '2026-11-30', stale: false, sparkline: [100_000, 121_000, 90_000, 136_562], liquid: true, ...extra })
const tx = (id: number, posted_on: string, description: string, amount_minor: number, category: string | null) => ({ id, account_id: 1, posted_on, amount_minor, currency: 'GBP', description, payee: description, category, excluded: false })
const mortgage = {
  account_id: 7, name: 'Home loan', currency: 'GBP', configured: true, payment_day: 12, basis: 'daily',
  anchor: { as_of: '2026-11-30', balance_minor: 19_040_000 },
  terms: [{ id: 3, effective_from: '2023-04-01', rate: '4.19', payment_minor: 156_500 }],
  overpayments: [{ id: 4, on: '2026-06-15', amount_minor: 350_000, note: 'bonus' }],
  summary: { repaid_on: '2047-05-12', never_repaid: false, total_interest_minor: 11_824_000, months_left: 246, current_rate: '4.19', current_payment_minor: 156_500, warnings: [] },
  schedule: Array.from({ length: 6 }, (_, i) => ({ start: '2026-12-01', end: `2027-0${i + 1}-12`, opening_minor: 0, interest_minor: 0, payment_minor: 156_500, overpayment_minor: 0, principal_minor: 0, closing_minor: 19_000_000 - i * 100_000 })),
  drift: [{ from_date: '2026-10-31', to_date: '2026-11-30', expected_minor: 19_040_300, actual_minor: 19_040_000, difference_minor: -300 }],
  overpaid_this_year_minor: 350_000,
}

let handlers: Record<string, (path: string) => unknown>
const calls = () => vi.mocked(api.get).mock.calls.map((c) => String(c[0]))
beforeEach(() => {
  // The month list counts back from today: freeze it so the months the tests pick stay in range.
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-12-01T12:00:00'))
  vi.clearAllMocks()
  sessionStorage.clear()
  handlers = {
    '/meta': () => metaFixture,
    '/members': () => membersFixture,
    '/close/status': () => ({}),
    '/accounts': () => accounts,
    '/reports/overview': () => ({ ...overviewFixture, accounts: [row(1, 'Joint Bills'), row(7, 'Home loan', { kind: 'liability', type: 'mortgage', native_balance: 19_040_000, gbp_balance: 19_040_000 })] }),
    '/snapshots': (p) => (p.includes('account_id=7') ? [{ id: 2, account_id: 7, as_of: '2026-11-30', amount_minor: 19_040_000, currency: 'GBP', source: 'statement' }] : [{ id: 1, account_id: 1, as_of: '2026-11-30', amount_minor: 136_562, currency: 'GBP', source: 'statement' }]),
    '/markets': () => ({ as_of: '2026-11-28T16:30:00', summary: {}, holdings: [], foreign: [], positions: [] }),
    '/transactions': () => ({ total: 3, items: [tx(11, '2026-11-28', 'Corner Grocer', -5840, 'Food'), tx(12, '2026-11-25', 'PAYPAL *KX88', -2399, null), tx(13, '2026-11-14', 'From Sam Current', 110_000, 'Own transfer')] }),
    '/categories/suggestions': () => ({ categories: ['Food', 'Shopping'], payees: [] }),
    '/planner': () => ({ as_of: '2026-11-30', currency: 'GBP', start: '2026-12-01', end: '2026-12-14', source_account_id: 1, shortfall_minor: 0, income_minor: 0, outgoings_minor: 0, notes: [], items: [], transfers: [], accounts: [{ account_id: 1, name: 'Joint Bills', buffer_minor: 50_000, first_breach: null, lowest_before_minor: 60_000, events: [{ on: '2026-12-02', label: 'Council Tax', amount_minor: -16_800, kind: 'item' }] }] }),
    '/mortgages/7': () => mortgage,
    '/savings': () => [{ account_id: 40, name: 'Joint Savings', type: 'savings', currency: 'GBP', terms: [{ id: 8, effective_from: '2026-01-01', rate: '4.10', fixed_until: '2027-03-03' }], current: { effective_from: '2026-01-01', rate: '4.10', fixed_until: '2027-03-03', days_left: 92 }, maturing_soon: false, balance: null, accrued_minor: 0, estimated_minor: null, is_estimate: false }],
    '/accounts/1/imports': () => [{ batch_id: 12, created_at: '2026-12-01T09:30:00', kind: 'Northbank CSV', file_name: 'nov.csv', accounts: ['Joint Bills'], period_start: '2026-11-01', period_end: '2026-11-30', transactions: 84, balances: 29, undone_at: null }],
    '/accounts/1/usage': () => ({ snapshots: 3, transactions: 40, positions: 0, flows: 0 }),
  }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const key = Object.keys(handlers).sort((a, b) => b.length - a.length).find((k) => path === k || path.startsWith(`${k}?`))
    if (!key) throw new Error(`unexpected ${path}`)
    return handlers[key](path)
  })
  vi.mocked(api.put).mockResolvedValue({})
  vi.mocked(api.post).mockResolvedValue({})
  vi.mocked(api.delete).mockResolvedValue(undefined)
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  vi.useRealTimers()
})

describe('Account detail', () => {
  it('has the sections each kind of account needs, the first by default', () => {
    expect(tabsFor('current', false)).toEqual(['activity', 'balances', 'details'])
    expect(tabsFor('mortgage', false)).toEqual(['repayment', 'balances', 'details'])
    expect(tabsFor('investment', false)).toEqual(['holdings', 'balances', 'details'])
    expect(tabsFor('pension', true)).toEqual(['holdings', 'balances', 'details'])
    expect(tabsFor('property', false)).toEqual(['balances', 'details'])
  })

  it('opens with the name, owners, balance and where it came from, and keeps the tab in the address', async () => {
    const page = renderAt(<AccountDetail />, '/accounts/1', '/accounts/:id')
    expect(await screen.findByRole('heading', { name: /Joint Bills/, level: 1 })).toBeInTheDocument()
    expect(screen.getByText('Northbank current account, Alex and Sam 50/50')).toBeInTheDocument()
    expect(screen.getByText('£1,365.62')).toBeInTheDocument()
    expect(screen.getByText('30 November, statement')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Accounts' })).toHaveAttribute('href', '/accounts')
    await userEvent.click(screen.getByRole('tab', { name: 'Balances' }))
    expect(page.params().get('tab')).toBe('balances')
    expect(await screen.findByRole('region', { name: 'Balance records' })).toBeInTheDocument()
  })

  it('shows a month of activity and names a payment that needs a category', async () => {
    renderAt(<AccountDetail />, '/accounts/1', '/accounts/:id')
    expect(await screen.findByText('3 transactions, 1 needs a category')).toBeInTheDocument()
    expect(calls().some((c) => c.startsWith('/transactions?account_id=1&month='))).toBe(true)
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Category for PAYPAL *KX88 on 25 Nov' }), 'Shopping')
    expect(api.put).toHaveBeenCalledWith('/transactions/12', { category: 'Shopping' })
    expect(screen.getByText('+£1,100.00')).toBeInTheDocument()
  })

  it('lists what each file added under Imports, and reloads the account after an undo', async () => {
    renderAt(<AccountDetail />, '/accounts/1', '/accounts/:id')
    const card = await screen.findByRole('region', { name: /Imports/ })
    expect(card).toHaveTextContent('Northbank CSV')
    expect(card).toHaveTextContent('84 payments, 29 balances')
    expect(calls()).toContain('/accounts/1/imports')
    vi.mocked(api.delete).mockResolvedValueOnce({ transactions: 84, balances: 29 })
    const before = calls().filter((c) => c === '/accounts').length
    await userEvent.click(within(card).getByRole('button', { name: /^Undo/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Undo import' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/imports/12'))
    await waitFor(() => expect(calls().filter((c) => c === '/accounts').length).toBeGreaterThan(before))
  })

  it('has no Imports card for an account that never had a file imported', async () => {
    handlers['/accounts/1/imports'] = () => []
    renderAt(<AccountDetail />, '/accounts/1', '/accounts/:id')
    await screen.findByText('3 transactions, 1 needs a category')
    expect(screen.queryByRole('region', { name: /Imports/ })).not.toBeInTheDocument()
  })

  it('searches this account and changes month through the address', async () => {
    const page = renderAt(<AccountDetail />, '/accounts/1', '/accounts/:id')
    await userEvent.type(await screen.findByRole('searchbox', { name: 'Search this account' }), 'grocer{Enter}')
    expect(page.params().get('q')).toBe('grocer')
    await waitFor(() => expect(calls().some((c) => c.includes('q=grocer'))).toBe(true))
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Month' }), '2026-10')
    expect(page.params().get('month')).toBe('2026-10')
  })

  it('counts months in local time: just after midnight on the 1st the new month is already there', async () => {
    vi.stubEnv('TZ', 'Pacific/Auckland') // 13 hours ahead of UTC in October
    vi.setSystemTime(new Date(2026, 9, 1, 0, 30)) // 1 October, 00:30 in Auckland; still 30 September in UTC
    handlers['/transactions'] = () => ({ total: 0, items: [] })
    renderAt(<AccountDetail />, '/accounts/1', '/accounts/:id')
    const month = await screen.findByRole('combobox', { name: 'Month' })
    expect((month as HTMLSelectElement).value).toBe('2026-10')
  })

  it('shows the balance over a year with the buffer and what is coming up', async () => {
    renderAt(<AccountDetail />, '/accounts/1', '/accounts/:id')
    expect(await screen.findByText(/Buffer £500\. Lowest this year: £900 in/)).toBeInTheDocument()
    const coming = screen.getByRole('region', { name: /Coming up/ })
    expect(coming).toHaveTextContent('Council Tax')
    expect(screen.getByRole('link', { name: 'Add a statement' })).toHaveAttribute('href', '/inbox?step=1')
  })

  it('shows a mortgage’s figures, the statement check and its rates and overpayments', async () => {
    renderAt(<AccountDetail />, '/accounts/7', '/accounts/:id')
    expect(await screen.findByText('4.19%')).toBeInTheDocument()
    expect(screen.getByText('on the 12th')).toBeInTheDocument()
    expect(screen.getByText('May 2047')).toBeInTheDocument()
    expect(screen.getByText('20 years 6 months left')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Statement check' })).toHaveTextContent('Agrees')
    expect(screen.getByRole('region', { name: 'Statement check' })).toHaveTextContent('The November balance is within £3 of what Njord worked out.')
    expect(screen.getByRole('region', { name: /Overpayments/ })).toHaveTextContent('£3,500 this year')
    expect(screen.getByText('−£190,400')).toBeInTheDocument()
  })

  it('asks the server for a what-if overpayment and says what it would do', async () => {
    handlers['/mortgages/7'] = (p) => (p.includes('extra_monthly') ? { ...mortgage, what_if: { extra_monthly_minor: 20_000, repaid_on: '2042-03-12', months_left: 184, total_interest_minor: 9_694_000, interest_saved_minor: 2_130_000, schedule: mortgage.schedule } } : mortgage)
    renderAt(<AccountDetail />, '/accounts/7', '/accounts/:id')
    expect(await screen.findByText(/with £200 a month extra, paid off 2042, £21,300 less interest/, {}, { timeout: 2000 })).toBeInTheDocument()
    expect(calls()).toContain('/mortgages/7?extra_monthly=200.00')
  })

  it('adds a rate change from a dialog', async () => {
    renderAt(<AccountDetail />, '/accounts/7', '/accounts/:id')
    await userEvent.click(await screen.findByRole('button', { name: 'Add a rate change' }))
    const dialog = screen.getByRole('dialog', { name: 'Add a rate change' })
    await userEvent.type(within(dialog).getByLabelText('Monthly payment'), '1,600.00')
    await userEvent.type(within(dialog).getByLabelText('Rate %'), '4.5')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add rate' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/mortgages/7/terms', expect.objectContaining({ rate: '4.5', payment: '1,600.00' })))
  })

  it('records a balance and deletes one only after a second click (moved from Balances)', async () => {
    renderAt(<AccountDetail />, '/accounts/1?tab=balances', '/accounts/:id')
    const field = await screen.findByLabelText('Balance (GBP)')
    await userEvent.type(field, '12.34a5')
    expect(field).toHaveValue('12.34')
    await userEvent.click(screen.getByRole('button', { name: 'Save balance' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/snapshots', expect.objectContaining({ account_id: 1, amount: '12.34' })))
    await userEvent.click(screen.getByRole('button', { name: 'Delete the balance of 30 Nov 2026' }))
    expect(api.delete).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm delete' }))
    expect(api.delete).toHaveBeenCalledWith('/snapshots/1')
  })

  it('changes the currency of an account that holds nothing yet, and says why one that does cannot', async () => {
    renderAt(<AccountDetail />, '/accounts/1?tab=details', '/accounts/:id')
    const card = await screen.findByRole('region', { name: 'About this account' })
    await userEvent.selectOptions(within(card).getByLabelText('Currency of this account'), 'EUR')
    await userEvent.click(within(card).getByRole('button', { name: 'Change currency' }))
    expect(api.put).toHaveBeenCalledWith('/accounts/1/currency', { currency: 'EUR' })
    vi.mocked(api.put).mockRejectedValueOnce(new ApiError(409, 'Alex Current already holds balances in GBP: add a new account in the other currency instead'))
    await userEvent.selectOptions(within(card).getByLabelText('Currency of this account'), 'USD')
    await userEvent.click(within(card).getByRole('button', { name: 'Change currency' }))
    expect(await screen.findByText(/already holds balances in GBP/)).toBeInTheDocument()
  })

  it('saves new owner shares and shows a refusal from the server', async () => {
    vi.mocked(api.put).mockRejectedValueOnce(new ApiError(422, 'shares must total 100%'))
    renderAt(<AccountDetail />, '/accounts/1?tab=details', '/accounts/:id')
    const card = await screen.findByRole('region', { name: 'Owners and shares' })
    const fields = within(card).getAllByRole('textbox')
    await userEvent.clear(fields[0])
    await userEvent.type(fields[0], '70')
    expect(within(card).getByRole('button', { name: 'Save shares' })).toBeDisabled()
    await userEvent.clear(fields[1])
    await userEvent.type(fields[1], '30')
    await userEvent.click(within(card).getByRole('button', { name: 'Save shares' }))
    expect(api.put).toHaveBeenCalledWith('/accounts/1/owners', { owners: [{ member_id: 1, share_bp: 7000 }, { member_id: 2, share_bp: 3000 }] })
    expect(await screen.findByText('shares must total 100%')).toBeInTheDocument()
  })

  it('says what deleting would erase and goes back to Accounts after it (moved from Accounts)', async () => {
    const page = renderAt(<AccountDetail />, '/accounts/1?tab=details', '/accounts/:id')
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Joint Bills' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete Joint Bills?' })
    expect(await within(dialog).findByText(/3 balances, 40 transactions and 0 share lines/)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete permanently' }))
    expect(api.delete).toHaveBeenCalledWith('/accounts/1')
    await waitFor(() => expect(page.location()).toBe('/accounts'))
  })

  it('shows the savings rate with its fixed end and takes a new one (moved from Savings)', async () => {
    renderAt(<AccountDetail />, '/accounts/40?tab=details', '/accounts/:id')
    const rates = await screen.findByRole('region', { name: 'Rates' })
    expect(rates).toHaveTextContent('4.10% AER, fixed until 3 Mar 2027.')
    await userEvent.type(within(rates).getByLabelText('Rate % (AER)'), '4.25')
    await userEvent.click(within(rates).getByRole('button', { name: 'Add rate' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/savings/40/terms', expect.objectContaining({ rate: '4.25' })))
  })

  it('says so when the account does not exist', async () => {
    renderAt(<AccountDetail />, '/accounts/999', '/accounts/:id')
    expect(await screen.findByText(/There is no such account/)).toBeInTheDocument()
  })
})
