import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { membersFixture, metaFixture, overviewFixture } from '../../test-fixtures'
import { renderAt, windowWidth } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import Accounts from './Accounts'

const owner = (id: number, name: string, bp = 10000) => ({ member_id: id, member_name: name, share_bp: bp })
const acct = (id: number, name: string, type: string, owners = [owner(1, 'Alex')], extra = {}) => ({
  id, institution_id: 1, institution: id > 5 ? 'Harbour' : 'Northbank', name, type, kind: ['mortgage', 'credit_card'].includes(type) ? 'liability' : 'asset', currency: type === 'investment' ? 'USD' : 'GBP',
  status: 'active', liquid: true, closed_on: null, owners, ...extra,
})
const accounts = [
  acct(1, 'Joint Savings', 'savings', [owner(1, 'Alex', 5000), owner(2, 'Sam', 5000)]),
  acct(2, 'Sam USD', 'investment', [owner(2, 'Sam')]),
  acct(3, 'House', 'property', [owner(1, 'Alex', 5000), owner(2, 'Sam', 5000)]),
  acct(4, 'Euro Pot', 'savings'),
  acct(5, 'Mortgage', 'mortgage', [owner(1, 'Alex', 5000), owner(2, 'Sam', 5000)]),
  acct(6, 'Card', 'credit_card'),
  acct(9, 'Old Saver', 'savings', [owner(1, 'Alex')], { status: 'closed', closed_on: '2026-03-01' }),
]
const close = {
  month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null,
  accounts: [{ account_id: 4, name: 'Euro Pot', has_balance: false, needs_statement: false, has_statement: false }],
  balances_missing: 1, statements_missing: 0, payees_need_category: 0, done: 5, total: 6,
}

let handlers: Record<string, (path: string) => unknown>
const calls = () => vi.mocked(api.get).mock.calls.map((c) => String(c[0]))
beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-12-01T12:00:00'))
  handlers = {
    '/meta': () => metaFixture,
    '/members': () => membersFixture,
    '/close/status': () => close,
    '/reports/overview': () => ({
      ...overviewFixture,
      accounts: [
        ...overviewFixture.accounts,
        { account_id: 5, name: 'Mortgage', institution: 'Northbank', type: 'mortgage', kind: 'liability', currency: 'GBP', native_balance: 19_900_000, gbp_balance: 19_900_000, last_as_of: '2026-02-28', stale: false, sparkline: [20_000_000, 19_900_000], liquid: false },
        { account_id: 6, name: 'Card', institution: 'Harbour', type: 'credit_card', kind: 'liability', currency: 'GBP', native_balance: 40_000, gbp_balance: 40_000, last_as_of: '2026-02-28', stale: false, sparkline: [30_000, 40_000], liquid: true },
      ],
    }),
    '/accounts': () => accounts,
    '/fx-rates': () => [{ id: 1, as_of: '2026-11-22', base: 'USD', quote: 'GBP', rate: '0.75', source: 'manual' }],
    '/savings': () => [{ account_id: 1, name: 'Joint Savings', type: 'savings', currency: 'GBP', terms: [], current: { effective_from: '2026-01-01', rate: '4.10', fixed_until: '2027-03-03', days_left: 20 }, maturing_soon: true, balance: null, accrued_minor: 0, estimated_minor: null, is_estimate: false }],
    '/markets': () => ({ as_of: '2026-11-30', reporting_currency: 'GBP', summary: {}, holdings: [], foreign: [], positions: [] }),
    '/institutions': () => [{ id: 1, name: 'Northbank' }],
  }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const key = Object.keys(handlers).sort((a, b) => b.length - a.length).find((k) => path === k || path.startsWith(`${k}?`))
    if (!key) throw new Error(`unexpected ${path}`)
    return handlers[key](path)
  })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('Accounts', () => {
  it('groups accounts into ready money, long term and owed, with the totals the server worked out', async () => {
    renderAt(<Accounts />, '/accounts')
    const ready = await screen.findByRole('region', { name: /Ready money/ })
    expect(ready).toHaveTextContent('£13,101')
    expect(within(ready).getByRole('link', { name: /Joint Savings/ })).toHaveAttribute('href', '/accounts/1')
    expect(screen.getByRole('region', { name: /Long term/ })).toHaveTextContent('£101,000')
    const owed = screen.getByRole('region', { name: /Owed/ })
    expect(owed).toHaveTextContent('−£199,400')
    expect(within(owed).getByRole('link', { name: /Mortgage/ })).toHaveTextContent('−£199,000.00')
    expect(screen.getByText('6 accounts across 2 institutions')).toBeInTheDocument()
  })

  it('marks what needs attention on each row', async () => {
    renderAt(<Accounts />, '/accounts')
    const ready = await screen.findByRole('region', { name: /Ready money/ })
    expect(within(ready).getByRole('link', { name: /Euro Pot/ })).toHaveTextContent('No November balance')
    expect(within(ready).getByRole('link', { name: /Joint Savings/ })).toHaveTextContent('Fixed until 3 Mar')
    expect(within(ready).getByRole('link', { name: /Sam USD/ })).toHaveTextContent('Rate 9 days old')
  })

  it('shows the original amount, small, under the converted one for an account in another currency', async () => {
    renderAt(<Accounts />, '/accounts')
    const ready = await screen.findByRole('region', { name: /Ready money/ })
    const usd = within(ready).getByRole('link', { name: /Sam USD/ })
    expect(usd).toHaveTextContent('£1,500.00')
    expect(within(usd).getByText('$2,000.00')).toHaveClass('text-muted')
    expect(within(ready).getByRole('link', { name: /Joint Savings/ }).querySelector('[data-native]')).toBeNull()
  })

  it('says what the wealth is made of, by type, liquid against tied up', async () => {
    renderAt(<Accounts />, '/accounts')
    const made = await screen.findByRole('region', { name: /What it is made of/ })
    expect(made).toHaveTextContent('£13,101 liquid, £101,000 tied up')
    expect(within(made).getByRole('meter', { name: 'Property' })).toHaveAttribute('aria-valuetext', '£300,000')
    expect(made).toHaveTextContent('In other currencies: £1,500 (USD).')
    expect(made.id).toBe('made-of')
  })

  it('lists what needs a look, each with the link that fixes it', async () => {
    renderAt(<Accounts />, '/accounts')
    const look = await screen.findByRole('region', { name: 'Needs a look' })
    await waitFor(() => expect(look).toHaveTextContent('Euro Pot has no November balance.'))
    expect(within(look).getByRole('link', { name: 'Add it' })).toHaveAttribute('href', '/inbox?step=3')
    expect(look).toHaveTextContent('USD rate is 9 days old.')
    expect(look).toHaveTextContent('Joint Savings fix ends on 3 Mar.')
  })

  it('keeps closed accounts out of the groups, one disclosure away', async () => {
    renderAt(<Accounts />, '/accounts')
    await screen.findByRole('region', { name: /Ready money/ })
    expect(screen.queryByRole('link', { name: /Old Saver/ })).not.toBeVisible()
    await userEvent.click(screen.getByText('Closed accounts (1)'))
    expect(screen.getByRole('link', { name: 'Old Saver' })).toHaveAttribute('href', '/accounts/9')
  })

  it('groups by person or institution and keeps the choice in the address', async () => {
    const page = renderAt(<Accounts />, '/accounts')
    await screen.findByRole('region', { name: /Ready money/ })
    await userEvent.click(screen.getByRole('button', { name: 'By person' }))
    expect(page.params().get('by')).toBe('person')
    expect(screen.getByRole('region', { name: /^Joint/ })).toHaveTextContent('Joint Savings')
    expect(screen.getByRole('region', { name: /^Sam/ })).toHaveTextContent('Sam USD')
    await userEvent.click(screen.getByRole('button', { name: 'By institution' }))
    expect(screen.getByRole('region', { name: /^Harbour/ })).toBeInTheDocument()
  })

  it('asks for one person’s view when the switch says so', async () => {
    renderAt(<Accounts />, '/accounts?view=member:2')
    await screen.findByRole('region', { name: /Ready money/ })
    expect(calls().some((c) => c.startsWith('/reports/overview?view=member%3A2'))).toBe(true)
  })

  it('adds an account from a dialog, with shares in basis points (moved from the old page)', async () => {
    vi.mocked(api.post).mockResolvedValue({ id: 10 })
    renderAt(<Accounts />, '/accounts')
    await userEvent.click(await screen.findByRole('button', { name: 'Add account' }))
    const dialog = screen.getByRole('dialog', { name: 'Add an account' })
    await userEvent.type(within(dialog).getByLabelText('Account name'), 'New Saver')
    const shares = within(dialog).getAllByRole('textbox').filter((t) => (t as HTMLInputElement).value === '100' || (t as HTMLInputElement).value === '0')
    await userEvent.clear(shares[0])
    await userEvent.type(shares[0], '60')
    await userEvent.clear(shares[1])
    await userEvent.type(shares[1], '40')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add account' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/accounts', expect.objectContaining({ name: 'New Saver', owners: [{ member_id: 1, share_bp: 6000 }, { member_id: 2, share_bp: 4000 }] })))
  })

  it('the empty Accounts page leads to /start and keeps adding by hand', async () => {
    handlers['/reports/overview'] = () => ({ ...overviewFixture, accounts: [] })
    handlers['/accounts'] = () => []
    renderAt(<Accounts />, '/accounts')
    expect(await screen.findByText(/No accounts yet/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Start with your statements' })).toHaveAttribute('href', '/start')
    expect(screen.getByRole('button', { name: 'Add account' })).toBeInTheDocument()
  })

  it('opens Add account straight from the address (first run)', async () => {
    renderAt(<Accounts />, '/accounts?add=1')
    expect(await screen.findByRole('dialog', { name: 'Add an account' })).toBeInTheDocument()
  })

  it('keeps the page when the figures cannot be loaded, with a retry', async () => {
    handlers['/reports/overview'] = () => {
      throw new ApiError(500, 'boom')
    }
    renderAt(<Accounts />, '/accounts')
    expect(await screen.findByText('Could not load this.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('on a phone puts the badges on the second line and drops the sparklines', async () => {
    vi.stubGlobal('matchMedia', windowWidth(390))
    renderAt(<Accounts />, '/accounts')
    const ready = await screen.findByRole('region', { name: /Ready money/ })
    expect(within(ready).getByRole('link', { name: /Euro Pot/ })).toHaveTextContent('Bank · No November balance')
    expect(within(ready).queryByRole('img', { name: 'Balance trend' })).not.toBeInTheDocument()
  })
})
