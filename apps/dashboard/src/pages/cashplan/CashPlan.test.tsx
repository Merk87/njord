import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt, windowWidth } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import CashPlan from './CashPlan'

const pounds = { currency: 'GBP', native_opening_minor: null, fx_rate: null, fx_as_of: null }
const days = (values: number[]) => values.map((v, i) => ({ on: `2026-12-${String(i + 1).padStart(2, '0')}`, balance_minor: v }))
const plan = {
  as_of: '2026-11-30', currency: 'GBP', start: '2026-12-01', end: '2026-12-31', source_account_id: 1, shortfall_minor: 0,
  income_minor: 1000000, outgoings_minor: 1200000, notes: ['Joint Bills: the latest balance is from 2026-11-20, so payments made since are not in it.'],
  transfers: [{ from_account_id: 1, from_name: 'Alex Current', to_account_id: 2, to_name: 'Joint Bills', amount_minor: 43000, suggested_minor: 84000, by: '2026-12-10' }],
  accounts: [
    { ...pounds, account_id: 1, name: 'Alex Current', opening_minor: 200000, opening_as_of: '2026-11-30', buffer_minor: 20000, lowest_minor: 103900, lowest_before_minor: 187900, lowest_on: '2026-12-05', need_minor: 0, first_breach: null, closing_minor: 330000, events: [{ on: '2026-12-24', label: 'Acme Payroll', amount_minor: 800000, kind: 'item' }], daily: days([200000, 190000, 187900]), daily_before: days([200000, 190000, 187900]) },
    { ...pounds, account_id: 2, name: 'Joint Bills', opening_minor: 136500, opening_as_of: '2026-11-20', buffer_minor: 50000, lowest_minor: 50000, lowest_before_minor: 25900, lowest_on: '2026-12-14', need_minor: 43000, first_breach: '2026-12-12', closing_minor: 60000, events: [{ on: '2026-12-02', label: 'Council Tax', amount_minor: -16800, kind: 'item' }], daily: days([119700, 134000, 50000]), daily_before: days([119700, 50000, 25900]) },
  ],
  items: [
    { account_id: 2, key: 'DIRECT DEBIT TO IKANO BANK', direction: 'out', label: 'Direct Debit to Ikano Bank', detected_label: 'Direct Debit to Ikano Bank', amount_minor: 12000, detected_amount_minor: 12000, day: 4, months: 9, variable: false, source: 'history', ignored: false, overridden: false },
    { account_id: 2, key: 'DIRECT DEBIT TO PAYPAL', direction: 'out', label: 'Direct Debit to Paypal Payment', detected_label: 'Direct Debit to Paypal Payment', amount_minor: 14000, detected_amount_minor: 14000, day: 17, months: 9, variable: true, source: 'history', ignored: false, overridden: false },
    { account_id: 1, key: 'RECEIVED FROM ACME', direction: 'in', label: 'Acme Payroll', detected_label: 'Acme Payroll', amount_minor: 800000, detected_amount_minor: 800000, day: 24, months: 8, variable: false, source: 'history', ignored: false, overridden: false },
  ],
}

let handlers: Record<string, (path: string) => unknown>
const calls = () => vi.mocked(api.get).mock.calls.map((c) => String(c[0]))
beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  sessionStorage.clear()
  handlers = { '/meta': () => metaFixture, '/members': () => membersFixture, '/close/status': () => ({}), '/planner': () => plan }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const key = Object.keys(handlers).sort((a, b) => b.length - a.length).find((k) => path === k || path.startsWith(`${k}?`))
    if (!key) throw new Error(`unexpected ${path}`)
    return handlers[key](path)
  })
  vi.mocked(api.put).mockResolvedValue({ ok: true })
})
afterEach(() => vi.unstubAllGlobals())

describe('Cash plan', () => {
  it('opens on all accounts, with each account’s status as a chip', async () => {
    const page = renderAt(<CashPlan />, '/cash-plan')
    const chips = await screen.findByRole('group', { name: 'Account' })
    const first = within(chips).getAllByRole('button')[0]
    expect(first).toHaveAccessibleName('All accounts')
    expect(first).toHaveAttribute('aria-pressed', 'true')
    expect(within(chips).getByRole('button', { name: /Joint Bills.*dips/ })).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(within(chips).getByRole('button', { name: /Alex Current.*fine/ }))
    expect(page.params().get('account')).toBe('1')
    expect(screen.getByRole('region', { name: /Alex Current, day by day/ })).toBeInTheDocument()
  })

  it('goes back to all accounts after choosing one, and the address follows', async () => {
    const page = renderAt(<CashPlan />, '/cash-plan')
    const chips = await screen.findByRole('group', { name: 'Account' })
    await userEvent.click(within(chips).getByRole('button', { name: /Joint Bills/ }))
    expect(page.params().get('account')).toBe('2')
    expect(screen.getByRole('region', { name: /Joint Bills, day by day/ })).toBeInTheDocument()
    await userEvent.click(within(chips).getByRole('button', { name: 'All accounts' }))
    expect(page.params().get('account')).toBeNull()
    expect(within(chips).getByRole('button', { name: 'All accounts' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('region', { name: 'All accounts, day by day' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: /Joint Bills, day by day/ })).not.toBeInTheDocument()
  })

  it('draws every account on one chart if nothing moves, named in a legend and listed in a table', async () => {
    renderAt(<CashPlan />, '/cash-plan')
    const chart = await screen.findByRole('region', { name: 'All accounts, day by day' })
    expect(within(chart).getByRole('img', { name: 'All accounts over 30 days: Joint Bills drops to £259 on 3 Dec, below its £500 buffer; the rest stay above their buffers' })).toBeInTheDocument()
    const legend = within(chart).getByRole('list', { name: 'Legend' })
    expect(within(legend).getAllByRole('listitem').map((i) => i.textContent)).toEqual(['Alex Current', 'Joint Bills'])
    expect(chart).toHaveTextContent('A projection, not a balance.')
    await userEvent.click(within(chart).getByRole('button', { name: 'View as table' }))
    const table = within(chart).getByRole('table')
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Day', 'Alex Current', 'Joint Bills'])
    expect(table).toHaveTextContent('1 Dec 2026£2,000.00£1,197.00')
    expect(table).toHaveTextContent('2 Dec 2026£1,900.00£500.00')
    expect(table).toHaveTextContent('3 Dec 2026£1,879.00£259.00')
  })

  it('draws one line per account and marks only the lowest point that dips below its buffer', async () => {
    // jsdom has no layout: give the chart a size so Recharts draws it
    const rect = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(DOMRect.fromRect({ width: 640, height: 260 }))
    const width = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(640)
    const height = vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(260)
    onTestFinished(() => [rect, width, height].forEach((m) => m.mockRestore()))
    renderAt(<CashPlan />, '/cash-plan')
    const chart = await screen.findByRole('region', { name: 'All accounts, day by day' })
    await waitFor(() => expect(chart.querySelectorAll('.recharts-line')).toHaveLength(2))
    await waitFor(() => expect(chart.querySelectorAll('.recharts-reference-dot')).toHaveLength(1))
    expect(chart).toHaveTextContent('£259 on 3 Dec')
  })

  it('lists every suggested move on all accounts, each hidden on its own, and the dips nothing covers', async () => {
    const sam = { ...plan.accounts[1], account_id: 3, name: 'Sam Current', opening_as_of: '2026-11-30' }
    const holiday = { ...plan.accounts[1], account_id: 4, name: 'Holiday' }
    const toSam = { from_account_id: 1, from_name: 'Alex Current', to_account_id: 3, to_name: 'Sam Current', amount_minor: 20000, suggested_minor: 30000, by: '2026-12-08' }
    handlers['/planner'] = () => ({ ...plan, transfers: [plan.transfers[0], toSam], accounts: [...plan.accounts, sam, holiday] })
    renderAt(<CashPlan />, '/cash-plan')
    const todo = await screen.findByRole('region', { name: 'What to do' })
    expect(todo).toHaveTextContent('Move £840 from Alex Current to Joint Bills by 10 December.')
    expect(todo).toHaveTextContent('Move £300 from Alex Current to Sam Current by 8 December.')
    expect(todo).toHaveTextContent('Then Sam Current stays above its £500 buffer until 31 December.')
    expect(todo).toHaveTextContent('Holiday dips below its buffer and no other account has room to cover it.')
    expect(todo).not.toHaveTextContent('Joint Bills dips below its buffer')
    expect(todo).toHaveTextContent('latest balance is from 2026-11-20')
    expect(todo).toHaveTextContent('Expected in over 30 days: £10,000.00. Expected out: £12,000.00.')
    const moved = within(todo).getAllByRole('button', { name: 'I have moved it' })
    expect(moved).toHaveLength(2)
    expect(moved[1]).toHaveAccessibleDescription('Move £300 from Alex Current to Sam Current by 8 December.')
    await userEvent.click(within(todo).getAllByRole('button', { name: 'Not now' })[1])
    expect(todo).not.toHaveTextContent('Move £300')
    expect(todo).toHaveTextContent('Move £840 from Alex Current to Joint Bills by 10 December.')
    expect(within(todo).getAllByRole('button', { name: 'I have moved it' })).toHaveLength(1)
  })

  it('says nothing needs moving on all accounts when every account stays above its buffer', async () => {
    const fine = { ...plan.accounts[1], lowest_minor: 60000, lowest_before_minor: 60000, daily: days([119700, 80000, 60000]), daily_before: days([119700, 80000, 60000]) }
    handlers['/planner'] = () => ({ ...plan, transfers: [], accounts: [plan.accounts[0], fine] })
    renderAt(<CashPlan />, '/cash-plan')
    const todo = await screen.findByRole('region', { name: 'What to do' })
    expect(todo).toHaveTextContent('Nothing to move: every account stays above its buffer until 31 December.')
    expect(screen.getByRole('img', { name: 'All accounts over 30 days: every account stays above its buffer' })).toBeInTheDocument()
  })

  it('groups the payments the plan expects by account on all accounts', async () => {
    renderAt(<CashPlan />, '/cash-plan')
    const payments = await screen.findByRole('region', { name: /Payments the plan expects.*All accounts/ })
    const joint = within(payments).getByRole('group', { name: 'Joint Bills' })
    expect(within(joint).getByRole('switch', { name: 'Counts: Direct Debit to Ikano Bank' })).toBeInTheDocument()
    expect(within(joint).getByRole('switch', { name: 'Counts: Direct Debit to Paypal Payment' })).toBeInTheDocument()
    expect(within(joint).queryByRole('switch', { name: 'Counts: Acme Payroll' })).not.toBeInTheDocument()
    expect(within(within(payments).getByRole('group', { name: 'Alex Current' })).getByRole('switch', { name: 'Counts: Acme Payroll' })).toBeInTheDocument()
  })

  it('names each converted account on all accounts', async () => {
    const usd = { ...plan.accounts[0], account_id: 18, name: 'Revolut USD', currency: 'USD', native_opening_minor: 1200000, fx_rate: '0.76000000', fx_as_of: '2026-11-27' }
    handlers['/planner'] = () => ({ ...plan, accounts: [...plan.accounts, usd] })
    renderAt(<CashPlan />, '/cash-plan')
    const todo = await screen.findByRole('region', { name: 'What to do' })
    expect(todo).toHaveTextContent('Revolut USD: held in USD $12,000.00, converted at 0.76 (27 Nov 2026). Everything here is in pounds.')
  })

  it('offers no all accounts choice when there is only one account', async () => {
    handlers['/planner'] = () => ({ ...plan, transfers: [], accounts: [plan.accounts[0]] })
    renderAt(<CashPlan />, '/cash-plan')
    expect(await screen.findByRole('region', { name: /Alex Current, day by day/ })).toBeInTheDocument()
    expect(within(screen.getByRole('group', { name: 'Account' })).queryByRole('button', { name: 'All accounts' })).not.toBeInTheDocument()
  })

  it('draws the day by day line with the buffer and labels the lowest point from the plan', async () => {
    renderAt(<CashPlan />, '/cash-plan?account=2')
    const chart = await screen.findByRole('region', { name: /Joint Bills, day by day/ })
    expect(within(chart).getByRole('img', { name: 'Joint Bills over 30 days: drops to £259 on 3 Dec, below its £500 buffer' })).toBeInTheDocument()
    await userEvent.click(within(chart).getByRole('button', { name: 'View as table' }))
    expect(within(chart).getByRole('table')).toHaveTextContent('3 Dec 2026£259.00£500.00')
  })

  it('names every line and mark of the chart in a legend', async () => {
    renderAt(<CashPlan />, '/cash-plan?account=2')
    const chart = await screen.findByRole('region', { name: /Joint Bills, day by day/ })
    const legend = within(chart).getByRole('list', { name: 'Legend' })
    expect(within(legend).getAllByRole('listitem').map((i) => i.textContent)).toEqual(['If nothing moves', 'After the move', 'Buffer', 'Payment out'])
    expect(chart).not.toHaveTextContent('Solid:')
    await userEvent.click(within(screen.getByRole('group', { name: 'Account' })).getByRole('button', { name: /Alex Current/ }))
    const other = within(await screen.findByRole('region', { name: /Alex Current, day by day/ })).getByRole('list', { name: 'Legend' })
    expect(other).toHaveTextContent('Money in')
    expect(other).not.toHaveTextContent('After the move')
  })

  it('keeps the horizon in the address and asks the planner for it', async () => {
    const page = renderAt(<CashPlan />, '/cash-plan')
    const chart = await screen.findByRole('region', { name: /day by day/ })
    await userEvent.click(within(chart).getByRole('button', { name: '90 days' }))
    expect(page.params().get('days')).toBe('90')
    await waitFor(() => expect(calls()).toContain('/planner?days=90'))
  })

  it('says how much to move, from where, by when, and what happens then', async () => {
    renderAt(<CashPlan />, '/cash-plan')
    const todo = await screen.findByRole('region', { name: 'What to do' })
    expect(todo).toHaveTextContent('Move £840 from Alex Current to Joint Bills by 10 December.')
    expect(todo).toHaveTextContent('Then Joint Bills stays above its £500 buffer until 31 December. Alex Current keeps at least £1,039.')
    expect(todo).toHaveTextContent('It needs £430; the suggestion is rounded up.')
    expect(todo).toHaveTextContent('latest balance is from 2026-11-20')
  })

  it('shows the plan in the general currency it names', async () => {
    handlers['/planner'] = () => ({ ...plan, currency: 'EUR', accounts: plan.accounts.map((a) => ({ ...a, currency: 'EUR' })) })
    renderAt(<CashPlan />, '/cash-plan')
    const todo = await screen.findByRole('region', { name: 'What to do' })
    expect(todo).toHaveTextContent('Move €840 from Alex Current to Joint Bills by 10 December.')
    expect(todo).toHaveTextContent('above its €500 buffer')
  })

  it('hides the suggestion once moved, until the plan changes, and for the session on Not now', async () => {
    const first = renderAt(<CashPlan />, '/cash-plan')
    const todo = await screen.findByRole('region', { name: 'What to do' })
    await userEvent.click(within(todo).getByRole('button', { name: 'I have moved it' }))
    expect(todo).toHaveTextContent('You said you have moved it.')
    first.unmount()
    handlers['/planner'] = () => ({ ...plan, accounts: plan.accounts.map((a) => (a.account_id === 2 ? { ...a, opening_as_of: '2026-12-05' } : a)) })
    renderAt(<CashPlan />, '/cash-plan')
    const again = await screen.findByRole('region', { name: 'What to do' })
    await userEvent.click(within(again).getByRole('button', { name: 'Not now' }))
    expect(again).not.toHaveTextContent('Move £840')
  })

  it('warns when no account can cover it', async () => {
    handlers['/planner'] = () => ({ ...plan, shortfall_minor: 50000 })
    renderAt(<CashPlan />, '/cash-plan')
    expect(await screen.findByRole('alert')).toHaveTextContent('No current account can cover this without dropping below its own buffer.')
  })

  it('still draws the buffer line when the balance stays under it the whole time', async () => {
    // jsdom has no layout: give the chart a size so Recharts draws it (Recharts 3.11.3+ reads
    // clientWidth/clientHeight, earlier versions getBoundingClientRect)
    const rect = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(DOMRect.fromRect({ width: 640, height: 260 }))
    const width = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(640)
    const height = vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(260)
    onTestFinished(() => [rect, width, height].forEach((m) => m.mockRestore()))
    const under = { ...plan.accounts[1], opening_minor: 30000, lowest_minor: 20000, lowest_before_minor: 20000, daily: days([30000, 25000, 20000]), daily_before: days([30000, 25000, 20000]) }
    handlers['/planner'] = () => ({ ...plan, transfers: [], accounts: [plan.accounts[0], under] })
    renderAt(<CashPlan />, '/cash-plan?account=2')
    const chart = await screen.findByRole('region', { name: /Joint Bills, day by day/ })
    await waitFor(() => expect(chart.querySelector('.recharts-line')).not.toBeNull())
    expect(chart.querySelector('.recharts-reference-line')).not.toBeNull()
  })

  it('says nothing needs moving when the account stays above its buffer', async () => {
    renderAt(<CashPlan />, '/cash-plan?account=1')
    expect(await screen.findByText(/Nothing to move: Alex Current stays above its £200 buffer/)).toBeInTheDocument()
  })

  it('lets you switch off a payment that will not repeat, and the plan redraws (moved)', async () => {
    renderAt(<CashPlan />, '/cash-plan')
    const before = calls().filter((c) => c.startsWith('/planner')).length
    await userEvent.click(await screen.findByRole('switch', { name: 'Counts: Direct Debit to Paypal Payment' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/planner/items', { account_id: 2, key: 'DIRECT DEBIT TO PAYPAL', ignored: true }))
    await waitFor(() => expect(calls().filter((c) => c.startsWith('/planner')).length).toBeGreaterThan(before))
  })

  it('marks a payment that varies, changes its amount and renames it (moved)', async () => {
    renderAt(<CashPlan />, '/cash-plan')
    const payments = await screen.findByRole('region', { name: /Payments the plan expects/ })
    expect(payments).toHaveTextContent('varies, median of last 3')
    const input = within(payments).getByLabelText('Amount for Direct Debit to Paypal Payment')
    await userEvent.clear(input)
    await userEvent.type(input, '150.00')
    const row = input.closest('li')!
    await userEvent.click(within(row).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/planner/items', { account_id: 2, key: 'DIRECT DEBIT TO PAYPAL', amount: '150.00' }))
    await userEvent.click(within(payments).getByRole('button', { name: 'Rename Direct Debit to Ikano Bank' }))
    const name = within(payments).getByLabelText('Name for Direct Debit to Ikano Bank')
    await userEvent.clear(name)
    await userEvent.type(name, 'Sofa')
    await userEvent.click(within(payments).getByRole('button', { name: 'Save name' }))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/planner/items', { account_id: 2, key: 'DIRECT DEBIT TO IKANO BANK', label: 'Sofa' }))
  })

  it('shows the owner’s name with the bank wording underneath (moved)', async () => {
    handlers['/planner'] = () => ({ ...plan, items: [{ ...plan.items[0], label: 'Sofa' }, plan.items[1]] })
    renderAt(<CashPlan />, '/cash-plan')
    expect(await screen.findByText('Bank shows: Direct Debit to Ikano Bank')).toBeInTheDocument()
  })

  it('saves a buffer when you leave the field (moved)', async () => {
    renderAt(<CashPlan />, '/cash-plan')
    const input = await screen.findByLabelText('Buffer for Joint Bills')
    await userEvent.clear(input)
    await userEvent.type(input, '300.00')
    await userEvent.tab()
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/planner/buffers/2', { buffer: '300.00' }))
  })

  it('does not save a buffer it cannot read, and says why', async () => {
    renderAt(<CashPlan />, '/cash-plan')
    const input = await screen.findByLabelText('Buffer for Joint Bills')
    await userEvent.clear(input)
    await userEvent.type(input, '1,500')
    await userEvent.tab()
    expect(input).toHaveAccessibleDescription('1,500 could be 1500 or 1.500. Write 1500 for the whole number, or 1.500 for the decimal')
    expect(api.put).not.toHaveBeenCalledWith('/planner/buffers/2', expect.anything())
  })

  it('will not save an expected amount it cannot read', async () => {
    renderAt(<CashPlan />, '/cash-plan')
    const payments = await screen.findByRole('region', { name: /Payments the plan expects/ })
    const input = within(payments).getByLabelText('Amount for Direct Debit to Paypal Payment')
    await userEvent.clear(input)
    await userEvent.type(input, '150.555')
    expect(within(input.closest('li')!).getByRole('button', { name: 'Save' })).toBeDisabled()
  })

  it('shows a dollar account in pounds and says which rate was used (moved)', async () => {
    const usd = { ...plan.accounts[0], account_id: 18, name: 'Revolut USD', currency: 'USD', native_opening_minor: 1200000, fx_rate: '0.76000000', fx_as_of: '2026-11-27', lowest_before_minor: 912000, buffer_minor: 0 }
    handlers['/planner'] = () => ({ ...plan, transfers: [], accounts: [usd] })
    renderAt(<CashPlan />, '/cash-plan')
    expect(await screen.findByText(/Held in USD \$12,000\.00, converted at 0\.76 \(27 Nov 2026\)/)).toBeInTheDocument()
  })

  it('shows a failure with a retry', async () => {
    handlers['/planner'] = () => {
      throw new ApiError(500, 'boom')
    }
    renderAt(<CashPlan />, '/cash-plan')
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('puts what to do first on a phone, with the chart one tap away', async () => {
    vi.stubGlobal('matchMedia', windowWidth(390))
    renderAt(<CashPlan />, '/cash-plan')
    await screen.findByRole('region', { name: 'What to do' })
    expect(screen.queryByRole('region', { name: /day by day/ })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'See day by day' }))
    expect(screen.getByRole('region', { name: 'All accounts, day by day' })).toBeInTheDocument()
  })
})
