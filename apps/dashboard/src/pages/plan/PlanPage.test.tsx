import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { metaFixture } from '../../test-fixtures'
import { renderAt } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import PlanPage from './PlanPage'

const forecast = {
  is_projection: true, reporting_currency: 'GBP', months: 120,
  series: Array.from({ length: 121 }, (_, i) => ({ date: `2026-${String((i % 12) + 1).padStart(2, '0')}-28`, assets: 1000000 + i * 1000, liabilities: 500000, net_worth: 500000 + i * 1000 })),
  unallocated_minor: 65000, assumptions: [], mortgages: [{ account_id: 7, name: 'Home loan', repaid_on: '2051-01-01' }],
  warnings: [], notes: ['A projection, not a balance.'],
}
const accounts = [
  { id: 1, institution: 'Tidewell', name: 'Tidewell pot', currency: 'GBP', status: 'active', type: 'savings', kind: 'asset', owners: [] },
]
const members = [{ id: 1, name: 'Alex' }, { id: 2, name: 'Sam' }]
const flow = {
  id: 5, name: 'Rent received', direction: 'in', amount_minor: 65000, currency: 'GBP', frequency: 'monthly', day: 1,
  start_date: '2026-01-01', end_date: null, account_id: null, account_name: null,
  owners: [{ member_id: 1, member_name: 'Alex', share_bp: 5000 }, { member_id: 2, member_name: 'Sam', share_bp: 5000 }],
  monthly_equivalent_minor: 65000, recent: [{ period: '2026-11', planned_minor: 65000, actual_minor: null }],
}
const goal = { id: 2, name: 'Deposit', goal_currency: 'GBP', goal_target_minor: 2000000, currency: 'GBP', rate_missing: false, target_minor: 2000000, target_date: '2027-12-28', account_id: 1, account_name: 'Tidewell pot', current_minor: 100000, months: 13, projected_minor: 500000, shortfall_minor: 1500000, extra_monthly_minor: 115000, required_monthly_minor: 146000, on_track: false }

const ranged = {
  ...forecast,
  low: forecast.series.map((x) => ({ ...x, net_worth: x.net_worth - 10000 })),
  high: forecast.series.map((x) => ({ ...x, net_worth: x.net_worth + 10000 })),
}
let assumptions: unknown = [{ account_id: 1, name: 'Tidewell pot', type: 'savings', growth: '0.00' }]
const calls = () => vi.mocked(api.get).mock.calls.map((c) => String(c[0]))

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  assumptions = [{ account_id: 1, name: 'Tidewell pot', type: 'savings', growth: '0.00' }]
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/forecast/assumptions')) return assumptions
    if (path.startsWith('/forecast')) return ranged
    if (path === '/goals') return [goal, { ...goal, id: 3, name: 'Holiday', on_track: true, projected_minor: 300000, target_minor: 250000, goal_target_minor: 250000 }]
    if (path === '/flows') return [flow]
    if (path === '/accounts') return accounts
    if (path === '/members') return members
    if (path === '/meta') return metaFixture
    if (path.startsWith('/close/status')) return {}
    if (path.startsWith('/reports/overview')) return { kpis: {}, series: [{ date: '2025-12-31', assets: 900000, liabilities: 500000, net_worth: 400000 }] }
    throw new Error(`unexpected ${path}`)
  })
})

describe('Plan', () => {
  it('has the forecast, goals and scheduled money as tabs in the address', async () => {
    const page = renderAt(<PlanPage />, '/plan')
    expect(await screen.findByRole('tab', { name: 'Forecast' })).toHaveAttribute('aria-selected', 'true')
    await userEvent.click(screen.getByRole('tab', { name: 'Goals' }))
    expect(page.params().get('tab')).toBe('goals')
    expect(screen.getByRole('button', { name: 'Add a goal' })).toBeInTheDocument()
  })

  it('labels the forecast a projection, with its end value and range (moved)', async () => {
    renderAt(<PlanPage />, '/plan')
    const card = await screen.findByRole('region', { name: /Net worth forecast/ })
    expect(card).toHaveTextContent('A projection, never a balance')
    expect(await within(card).findByText(/£6,100 to £6,300 if growth is a point lower or higher/)).toBeInTheDocument()
    expect(card).toHaveTextContent('Solid: what happened. Dashed: projection. Shaded: if growth is 1 point higher or lower.')
    expect(card).toHaveTextContent(/appears in no account/)
  })

  it('keeps the horizon in the address and asks for it', async () => {
    const page = renderAt(<PlanPage />, '/plan')
    const card = await screen.findByRole('region', { name: /Net worth forecast/ })
    await userEvent.click(within(card).getByRole('button', { name: '10 years' }))
    expect(page.params().get('years')).toBe('10')
    await waitFor(() => expect(calls()).toContain('/forecast?months=120'))
  })

  it('saves a growth assumption and redraws the forecast (moved)', async () => {
    vi.mocked(api.put).mockResolvedValue({})
    renderAt(<PlanPage />, '/plan')
    const input = await screen.findByLabelText('Yearly growth for Tidewell pot')
    await userEvent.clear(input)
    await userEvent.type(input, '4.5')
    const before = calls().filter((c) => c.startsWith('/forecast?')).length
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/forecast/assumptions/1', { growth: '4.5' }))
    await waitFor(() => expect(calls().filter((c) => c.startsWith('/forecast?')).length).toBeGreaterThan(before))
    expect(screen.getByText(/Every figure here is yours to change\. Njord promises no returns\./)).toBeInTheDocument()
  })

  it('shows a rate that comes from fixed-rate terms as read-only (moved)', async () => {
    assumptions = [{ account_id: 1, name: 'Tidewell pot', type: 'savings', growth: '4.10', from_terms: true }]
    renderAt(<PlanPage />, '/plan')
    expect(await screen.findByText(/4\.10% AER from its fixed-rate terms/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Yearly growth for Tidewell pot')).not.toBeInTheDocument()
  })

  it('gives each goal a verdict and the fix in words (moved)', async () => {
    renderAt(<PlanPage />, '/plan?tab=goals')
    const deposit = await screen.findByRole('region', { name: 'Deposit' })
    expect(deposit).toHaveTextContent('Behind')
    expect(deposit).toHaveTextContent('£20,000 by Dec 2027, in Tidewell pot')
    expect(deposit).toHaveTextContent('£1,150 a month more needed.')
    expect(within(deposit).getByRole('meter', { name: 'Deposit progress' })).toHaveAttribute('aria-valuetext', '£1,000 of £20,000')
    expect(screen.getByRole('region', { name: 'Holiday' })).toHaveTextContent('On track: it reaches £3,000 by then.')
  })

  it('shows a goal made in another currency in its own, weighed in the general one, or says a rate is missing', async () => {
    const other = [
      { ...goal, goal_currency: 'EUR', goal_target_minor: 2300000 },
      { ...goal, id: 4, name: 'Car', goal_currency: 'USD', goal_target_minor: 1000000, rate_missing: true, target_minor: null, current_minor: null, on_track: null },
    ]
    const base = vi.mocked(api.get).getMockImplementation()!
    vi.mocked(api.get).mockImplementation(async (path: string) => (path === '/goals' ? other : base(path)))
    renderAt(<PlanPage />, '/plan?tab=goals')
    const deposit = await screen.findByRole('region', { name: 'Deposit' })
    expect(deposit).toHaveTextContent('€23,000 by')
    expect(deposit).toHaveTextContent('Made in EUR; weighed in GBP at today’s rate.')
    const car = screen.getByRole('region', { name: 'Car' })
    expect(car).toHaveTextContent('There is no USD to GBP rate yet')
    expect(within(car).getByRole('link', { name: 'Exchange rates' })).toHaveAttribute('href', '/settings/rates')
  })

  it('adds a goal from a dialog', async () => {
    vi.mocked(api.post).mockResolvedValue({ id: 9 })
    renderAt(<PlanPage />, '/plan?tab=goals')
    await userEvent.click(await screen.findByRole('button', { name: 'Add a goal' }))
    const dialog = screen.getByRole('dialog', { name: 'Add a goal' })
    await userEvent.type(within(dialog).getByLabelText('Goal'), 'Car')
    await userEvent.type(within(dialog).getByLabelText('Target (GBP)'), '5,000.00')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add goal' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/goals', expect.objectContaining({ name: 'Car', target: '5,000.00' })))
  })

  it('lists scheduled money and marks a month received as plain decimal text (moved)', async () => {
    vi.mocked(api.put).mockResolvedValue({ period: '2026-11' })
    renderAt(<PlanPage />, '/plan?tab=scheduled')
    const card = await screen.findByRole('region', { name: /Scheduled money/ })
    expect(await within(card).findByText('Rent received')).toBeInTheDocument()
    expect(card).toHaveTextContent('0 out, 1 in')
    expect(card).toHaveTextContent('Monthly on day 1')
    await userEvent.click(within(card).getByRole('button', { name: /mark rent received 2026-11 received/i }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/flows/5/entries/2026-11', { amount: '650.00' }))
  })

  it('takes the currency of the account a flow goes into, any currency', async () => {
    const withEuro = [...accounts, { id: 7, institution: 'Banco', name: 'Euro current', currency: 'EUR', status: 'active', type: 'current', kind: 'asset', owners: [] }]
    const base = vi.mocked(api.get).getMockImplementation()!
    vi.mocked(api.get).mockImplementation(async (path: string) => (path === '/accounts' ? withEuro : base(path)))
    vi.mocked(api.post).mockResolvedValue({ id: 9 })
    renderAt(<PlanPage />, '/plan?tab=scheduled')
    await screen.findByText('Rent received')
    await userEvent.click(screen.getByRole('button', { name: 'Add scheduled money' }))
    const dialog = screen.getByRole('dialog', { name: 'Add scheduled money' })
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Phone in Spain')
    await userEvent.selectOptions(within(dialog).getByLabelText('Where it goes'), 'Euro current (Banco)')
    await userEvent.type(within(dialog).getByLabelText('Amount (EUR)'), '20.00')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({ name: 'Phone in Spain', currency: 'EUR', account_id: 7 })
  })

  it('adds income that appears in no account, shared equally by default (moved)', async () => {
    vi.mocked(api.post).mockResolvedValue({ id: 9 })
    renderAt(<PlanPage />, '/plan?tab=scheduled')
    await screen.findByText('Rent received')
    await userEvent.click(screen.getByRole('button', { name: 'Add scheduled money' }))
    const dialog = screen.getByRole('dialog', { name: 'Add scheduled money' })
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Cash tips')
    await userEvent.type(within(dialog).getByLabelText('Amount (GBP)'), '100.00')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    const [path, body] = vi.mocked(api.post).mock.calls[0] as [string, Record<string, unknown>]
    expect(path).toBe('/flows')
    expect(body).toMatchObject({ name: 'Cash tips', direction: 'in', account_id: null, owners: [{ member_id: 1, share_bp: 5000 }, { member_id: 2, share_bp: 5000 }] })
  })
})
