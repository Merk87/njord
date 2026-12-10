import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import MarketsPage from './MarketsPage'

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
  summary: { owned_reporting_minor: 300000, unvested_reporting_minor: 3000000, foreign_reporting_minor: 915480, complete: true, owned_by_account: [] },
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

const pension = { ...accounts[0], id: 30, name: 'Alex Pension', type: 'pension', currency: 'GBP' }
let markets: unknown = data

beforeEach(() => {
  vi.clearAllMocks()
  markets = data
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/accounts') return [...accounts, pension]
    if (path === '/meta') return metaFixture
    if (path === '/members') return membersFixture
    if (path.startsWith('/close/status')) return {}
    return markets
  })
  vi.mocked(api.post).mockResolvedValue({ rates: 0, prices: 0, errors: [] })
  vi.mocked(api.delete).mockResolvedValue(undefined)
})
const show = () => renderAt(<MarketsPage />, '/markets')

describe('Markets', () => {
  it('leads with what you own, what is still to vest and the cash in other currencies, in pounds', async () => {
    show()
    const summary = await screen.findByRole('region', { name: 'Summary' })
    expect(summary).toHaveTextContent('Shares you own£3,000')
    expect(summary).toHaveTextContent('Still to vest£30,000')
    expect(summary).toHaveTextContent('Cash in other currencies£9,155')
    expect(summary).toHaveTextContent('not in net worth')
  })

  it('shows every converted figure in the general currency the answer names', async () => {
    markets = { ...data, reporting_currency: 'EUR' }
    show()
    const summary = await screen.findByRole('region', { name: 'Summary' })
    expect(summary).toHaveTextContent('Shares you own€3,000')
    const cash = screen.getByRole('region', { name: 'Cash in other currencies' })
    expect(within(cash).getByText('Worth in EUR')).toBeInTheDocument()
    expect(within(cash).getByText('+€34.80')).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: 'Open market' })).getByText('What you own, in EUR')).toBeInTheDocument()
  })

  it('warns when a figure is missing its exchange rate', async () => {
    markets = { ...data, summary: { ...data.summary, complete: false } }
    show()
    expect(await screen.findByText(/left out because an exchange rate is missing/)).toBeInTheDocument()
  })

  it('groups every account’s holdings under RSUs and Open market, and lists the foreign cash', async () => {
    show()
    const rsus = await screen.findByRole('region', { name: 'RSUs' })
    expect(within(rsus).getByRole('region', { name: 'ACME' })).toHaveTextContent('ACME RSUs')
    const open = screen.getByRole('region', { name: 'Open market' })
    expect(within(open).getByRole('region', { name: 'ACME' })).toHaveTextContent('ACME shares')
    const cash = screen.getByRole('region', { name: 'Cash in other currencies' })
    expect(within(cash).getByText('+£34.80')).toBeInTheDocument()
  })

  it('says under the grant figure how it is worked out, per share', async () => {
    show()
    const rsus = await screen.findByRole('region', { name: 'RSUs' })
    expect(within(rsus).getByText('Package vs grant price').parentElement).toHaveTextContent('(Latest price − grant price per share) × shares, over every lot with a grant price')
  })

  it('removes a lot after asking', async () => {
    show()
    const rsus = await screen.findByRole('region', { name: 'RSUs' })
    await userEvent.click(within(rsus).getByRole('button', { name: /Remove the 1000 shares/ }))
    await userEvent.click(within(rsus).getByRole('button', { name: 'Confirm delete' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/markets/positions/9'))
  })

  it('adds shares to any account that can hold them, a pension included', async () => {
    show()
    await userEvent.click(await screen.findByRole('button', { name: 'Add shares' }))
    const dialog = screen.getByRole('dialog', { name: 'Add shares' })
    expect(within(dialog).getByRole('option', { name: 'Alex Pension (GBP)' })).toBeInTheDocument()
    expect(within(dialog).getByRole('option', { name: 'ACME shares (USD)' })).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('refreshes prices on demand, says what it found and shows problems', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ rates: 3, prices: 12, errors: ['ACME: could not reach the price service'] })
    show()
    await userEvent.click(await screen.findByRole('button', { name: 'Refresh prices' }))
    expect(await screen.findByText(/3 exchange rates and 12 prices/)).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('ACME: could not reach the price service')
  })

  it('invites you to add the first holding when there is none', async () => {
    markets = { as_of: '2026-11-30', reporting_currency: 'GBP', summary: { owned_reporting_minor: 0, unvested_reporting_minor: 0, foreign_reporting_minor: 0, complete: true, owned_by_account: [] }, holdings: [], foreign: [], positions: [] }
    show()
    expect(await screen.findByText(/Add the shares you hold/)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Summary' })).not.toBeInTheDocument()
  })
})
