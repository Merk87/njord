import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api, ApiError } from '../../api/client'
import AddShares from './AddShares'

const places = [{ id: 20, name: 'ACME RSUs', currency: 'USD' }]
const lots = { lots: [
  { on: '2026-03-01', shares: '33.333333', vested: true },
  { on: '2027-03-01', shares: '33.333333', vested: false },
  { on: '2028-03-01', shares: '33.333334', vested: false },
] }
const posted = (path: string) => vi.mocked(api.post).mock.calls.filter(([p]) => String(p).startsWith(path))

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.post).mockImplementation(async (path: string) => (path.startsWith('/markets/packages/preview') ? lots : { id: 1, created: 3 }))
})

function open(onAdded = () => {}) {
  render(<AddShares places={places} onAdded={onAdded} onClose={() => {}} />)
}
async function basics() {
  await userEvent.selectOptions(screen.getByLabelText('Account'), '20')
  await userEvent.type(screen.getByLabelText('Ticker'), 'acme')
}
const kind = (name: string) => userEvent.click(screen.getByRole('radio', { name }))

describe('AddShares', () => {
  it('offers Bought and Sold for open market shares, and the RSU choices only for RSUs', async () => {
    open()
    expect(screen.getByRole('radio', { name: 'Bought' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'Sold' })).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Unvested' })).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/Grant price/)).not.toBeInTheDocument()
    await kind('RSU')
    for (const name of ['Vested', 'Unvested', 'Sold', 'Vesting schedule']) expect(screen.getByRole('radio', { name })).toBeInTheDocument()
    expect(screen.getByLabelText('Grant price per share')).toBeInTheDocument()
  })

  it('adds a purchase with its price in one action', async () => {
    const added = vi.fn()
    open(added)
    await basics()
    await userEvent.type(screen.getByLabelText('Shares'), '100')
    await userEvent.clear(screen.getByLabelText('Date'))
    await userEvent.type(screen.getByLabelText('Date'), '2026-09-01')
    await userEvent.type(screen.getByLabelText('Price per share'), '35.00')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/markets/positions', { account_id: 20, ticker: 'ACME', as_of: '2026-09-01', shares: '100', kind: 'open_market', side: 'buy', price: '35.00' }))
    await waitFor(() => expect(added).toHaveBeenCalled())
  })

  it('does not ask for a price on shares that have not vested, and wants a vest date in the future', async () => {
    open()
    await basics()
    await kind('RSU')
    await kind('Unvested')
    expect(screen.queryByLabelText('Price per share')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Vest date')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Shares'), '30')
    await userEvent.clear(screen.getByLabelText('Vest date'))
    await userEvent.type(screen.getByLabelText('Vest date'), '2020-01-01')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/vest date must be after today/i)
    expect(posted('/markets/positions')).toHaveLength(0)
    await userEvent.clear(screen.getByLabelText('Vest date'))
    await userEvent.type(screen.getByLabelText('Vest date'), '2099-03-15')
    await userEvent.type(screen.getByLabelText('Grant date'), '2026-03-01')
    await userEvent.type(screen.getByLabelText('Grant price per share'), '25')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/markets/positions', expect.objectContaining({ kind: 'rsu', side: 'buy', as_of: '2099-03-15', shares: '30', grant_date: '2026-03-01', grant_price: '25' })))
  })

  it('refuses a vested lot dated in the future and points to Unvested', async () => {
    open()
    await basics()
    await kind('RSU')
    await kind('Vested')
    await userEvent.type(screen.getByLabelText('Shares'), '30')
    await userEvent.clear(screen.getByLabelText('Date'))
    await userEvent.type(screen.getByLabelText('Date'), '2099-03-15')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/choose Unvested/i)
    expect(posted('/markets/positions')).toHaveLength(0)
  })

  it('records a sale', async () => {
    open()
    await basics()
    await kind('Sold')
    await userEvent.type(screen.getByLabelText('Shares'), '10')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/markets/positions', expect.objectContaining({ side: 'sell', shares: '10' })))
  })

  it('splits a package into blocks with a live preview and adds every block in one action', async () => {
    const added = vi.fn()
    open(added)
    await basics()
    await kind('RSU')
    await kind('Vesting schedule')
    await userEvent.type(screen.getByLabelText('Total shares'), '100')
    await userEvent.clear(screen.getByLabelText('First vest'))
    await userEvent.type(screen.getByLabelText('First vest'), '2026-03-01')
    const table = await screen.findByRole('table', { name: 'Vesting blocks' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(3)
    expect(rows[0]).toHaveTextContent('Vested')
    expect(rows[1]).toHaveTextContent('Unvested')
    expect(posted('/markets/packages/preview').at(-1)![1]).toMatchObject({ total: '100', first_vest: '2026-03-01', every_months: 12, blocks: 3 })
    await userEvent.type(screen.getByLabelText('Grant price per share'), '25')
    await userEvent.click(screen.getByRole('button', { name: 'Add 3 lots' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/markets/packages', expect.objectContaining({ account_id: 20, ticker: 'ACME', total: '100', first_vest: '2026-03-01', blocks: 3, grant_price: '25' })))
    await waitFor(() => expect(added).toHaveBeenCalled())
  })

  it('splits by percentages when asked and shows what the server says if they are wrong', async () => {
    vi.mocked(api.post).mockRejectedValue(new ApiError(422, 'the percentages must add up to 100'))
    open()
    await basics()
    await kind('RSU')
    await kind('Vesting schedule')
    await userEvent.type(screen.getByLabelText('Total shares'), '100')
    await userEvent.clear(screen.getByLabelText('First vest'))
    await userEvent.type(screen.getByLabelText('First vest'), '2026-03-01')
    await userEvent.selectOptions(screen.getByLabelText('Split'), 'percents')
    await userEvent.type(screen.getByLabelText('Percentages'), '30, 30')
    expect(await screen.findByRole('alert')).toHaveTextContent('the percentages must add up to 100')
    expect(screen.getByRole('button', { name: /Add/ })).toBeDisabled()
    expect(posted('/markets/packages/preview').at(-1)![1]).toMatchObject({ percents: ['30', '30'] })
  })

  it('keeps Add disabled until the account, ticker and shares are given', async () => {
    open()
    expect(screen.getByRole('button', { name: 'Add' })).toBeDisabled()
    await basics()
    await userEvent.type(screen.getByLabelText('Shares'), '5')
    expect(screen.getByRole('button', { name: 'Add' })).toBeEnabled()
  })

  it('drops what can never be part of a share field, and says why a number cannot be read', async () => {
    open()
    await userEvent.type(screen.getByLabelText('Ticker'), 'mt-ch$ 12345678')
    expect(screen.getByLabelText('Ticker')).toHaveValue('MT-CH1234567')
    await userEvent.type(screen.getByLabelText('Shares'), '12a.5555559')
    expect(screen.getByLabelText('Shares')).toHaveValue('12.5555559')
    await userEvent.type(screen.getByLabelText('Price per share'), '-3.2.1')
    expect(screen.getByLabelText('Price per share')).toHaveValue('3.2.1')
    await userEvent.tab()
    const reasons = screen.getAllByRole('alert').map((a) => a.textContent)
    expect(reasons).toEqual(['At most 6 decimals', 'Use a point only once, for the decimals; group thousands with a space, as in 1 234 567'])
  })

  it('says a grant price with a comma could be read two ways, instead of reading it as thousands', async () => {
    open()
    await kind('RSU')
    const field = screen.getByLabelText('Grant price per share')
    await userEvent.type(field, '22,880')
    await userEvent.tab()
    expect(field).toHaveAccessibleDescription('22,880 could be 22880 or 22.880. Write 22880 for the whole number, or 22.880 for the decimal')
  })

  it('limits blocks to digits and percentages to digits, points, commas and spaces', async () => {
    open()
    await kind('RSU')
    await kind('Vesting schedule')
    await userEvent.selectOptions(screen.getByLabelText('Split'), 'percents')
    await userEvent.type(screen.getByLabelText('Percentages'), '25, 2x5; 50%')
    expect(screen.getByLabelText('Percentages')).toHaveValue('25, 25 50')
  })
})
