import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ThemeProvider } from '../../theme'
import type { Account } from '../../types'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import { BalancesTab } from './BalancesTab'
import { HoldingsTab } from './HoldingsTab'

const series = [
  { date: '2026-11-25', price: '38.00', value_minor: 380000, value_reporting_minor: 285000 },
  { date: '2026-11-27', price: '40.00', value_minor: 400000, value_reporting_minor: 300000 },
]
const base = {
  account_id: 20, account_name: 'ACME shares', ticker: 'ACME', currency: 'USD', price: '40.00', price_on: '2026-11-27',
  grant_gain_minor: null, upcoming: [], unvested_shares: '0', unvested_value_minor: 0, unvested_value_reporting_minor: 0, series,
}
const openMarket = {
  ...base, kind: 'open_market', shares: '100', value_minor: 400000, value_reporting_minor: 300000,
  cost_minor: 350000, cost_reporting_minor: 260000, cost_estimated: false, gain_minor: 50000, gain_reporting_minor: 40000,
  lots: [{ id: 5, on: '2026-09-01', shares: '100', vested: true, price: '35.00', grant_date: null, grant_price: null, value_minor: 400000 }],
}
const unvestedRsu = {
  ...base, account_id: 21, account_name: 'ACME RSUs', kind: 'rsu', shares: '0', value_minor: 0, value_reporting_minor: 0,
  cost_minor: 0, cost_reporting_minor: 0, cost_estimated: false, gain_minor: 0, gain_reporting_minor: 0,
  upcoming: [{ on: '2027-03-16', shares: '1000', added: '1000', value_minor: 4000000 }],
  unvested_shares: '1000', unvested_value_minor: 4000000, unvested_value_reporting_minor: 3000000, grant_gain_minor: 2000000,
  lots: [{ id: 9, on: '2027-03-16', shares: '1000', vested: false, price: null, grant_date: '2026-03-16', grant_price: '20', value_minor: 4000000 }],
}
const data = {
  as_of: '2026-11-30',
  reporting_currency: 'GBP',
  summary: { owned_reporting_minor: 300000, unvested_reporting_minor: 3000000, foreign_reporting_minor: 915480, complete: true, owned_by_account: [{ account_id: 20, owned_reporting_minor: 300000, complete: true }, { account_id: 21, owned_reporting_minor: 0, complete: true }] },
  holdings: [openMarket, unvestedRsu],
  foreign: [{
    account_id: 18, name: 'Revolut USD', currency: 'USD', native_minor: 1200000, reporting_minor: 915480, rate: '0.7629', since: '2026-11-16', fx_effect_minor: 3480,
    series: [
      { date: '2026-11-16', native_minor: 1200000, rate: '0.76', reporting_minor: 912000 },
      { date: '2026-11-30', native_minor: 1200000, rate: '0.7629', reporting_minor: 915480 },
    ],
  }],
  positions: [],
}
const accounts = [
  { id: 20, institution_id: 1, institution: 'Fidelity', name: 'ACME shares', type: 'investment', kind: 'asset', currency: 'USD', status: 'active', liquid: true, closed_on: null, owners: [] },
]

const rsuAccount = { ...accounts[0], id: 21, name: 'ACME RSUs' }
const usd = { ...accounts[0], id: 18, name: 'Revolut USD', type: 'current' }
let markets: unknown = data

function show(account: unknown) {
  render(
    <ThemeProvider>
      <MemoryRouter>
        <HoldingsTab account={account as Account} row={null} onChanged={() => {}} />
      </MemoryRouter>
    </ThemeProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  markets = data
  vi.mocked(api.get).mockImplementation(async (path: string) => (path === '/accounts' ? accounts : path.startsWith('/snapshots') ? [] : markets))
  vi.mocked(api.post).mockResolvedValue({ rates: 0, prices: 0, errors: [] })
  vi.mocked(api.delete).mockResolvedValue(undefined)
})

describe('Holdings (moved from Markets)', () => {
  it('shows only this account’s holdings, with what you own and the gain', async () => {
    show(accounts[0])
    const card = await screen.findByRole('region', { name: 'ACME' })
    expect(within(card).getByText('£3,000.00')).toBeInTheDocument()
    expect(within(card).getByText(/100 shares · \$4,000\.00/)).toBeInTheDocument()
    expect(within(card).getByText('+£400.00')).toBeInTheDocument()
    expect(within(card).getByText(/Paid £2,600\.00 at each day’s rate/)).toBeInTheDocument()
    expect(screen.getAllByRole('region', { name: 'ACME' })).toHaveLength(1)
    expect(screen.getByText('Prices from 30 November')).toBeInTheDocument()
  })

  it('shows what the account holds as the server added it up, and says when a rate is missing', async () => {
    markets = { ...data, summary: { ...data.summary, owned_by_account: [{ account_id: 20, owned_reporting_minor: 123_456, complete: false }] } }
    show(accounts[0])
    const held = await screen.findByRole('region', { name: 'Held here' })
    expect(held).toHaveTextContent('£1,235')
    expect(held).toHaveTextContent('Some shares have no exchange rate yet and are not counted.')
  })

  it('does not fill an RSU card with zeros when nothing has vested, and lists the schedule', async () => {
    show(rsuAccount)
    const card = await screen.findByRole('region', { name: 'ACME' })
    expect(within(card).getByText('Nothing yet')).toBeInTheDocument()
    expect(within(card).getByText('No block has vested')).toBeInTheDocument()
    expect(within(card).queryByText('$0.00')).not.toBeInTheDocument()
    const row = within(within(card).getByRole('table', { name: 'Lots of ACME' })).getAllByRole('row')[1]
    expect(row).toHaveTextContent('16 Mar 2027')
    expect(row).toHaveTextContent('Unvested')
  })

  it('removes a lot after asking', async () => {
    show(rsuAccount)
    const card = await screen.findByRole('region', { name: 'ACME' })
    await userEvent.click(within(card).getByRole('button', { name: /Remove the 1000 shares/ }))
    await userEvent.click(within(card).getByRole('button', { name: 'Confirm delete' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/markets/positions/9'))
  })

  it('opens one form in a dialog to add shares to this account, and closes it again', async () => {
    show(accounts[0])
    await userEvent.click(await screen.findByRole('button', { name: 'Add shares' }))
    const dialog = screen.getByRole('dialog', { name: 'Add shares' })
    expect(within(dialog).getByRole('radio', { name: 'Open market' })).toBeChecked()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('refreshes prices on demand, says what it found and shows problems', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ rates: 3, prices: 12, errors: ['ACME: could not reach the price service'] })
    show(accounts[0])
    await userEvent.click(await screen.findByRole('button', { name: 'Refresh prices' }))
    expect(await screen.findByText(/3 exchange rates and 12 prices/)).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('ACME: could not reach the price service')
  })

  it('invites you to add the first holding when there is none', async () => {
    markets = { ...data, holdings: [] }
    show(accounts[0])
    expect(await screen.findByText(/Nothing held here yet/)).toBeInTheDocument()
  })

  it('shows foreign cash with how much the exchange rate moved it, on the account’s Balances', async () => {
    render(
      <ThemeProvider>
        <MemoryRouter>
          <BalancesTab account={usd as unknown as Account} onChanged={() => {}} />
        </MemoryRouter>
      </ThemeProvider>,
    )
    const card = await screen.findByRole('region', { name: 'Revolut USD' })
    expect(within(card).getByText('$12,000.00')).toBeInTheDocument()
    expect(within(card).getByText('+£34.80')).toBeInTheDocument()
  })
})
