import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { membersFixture, metaFixture, overviewFixture } from '../../test-fixtures'
import { renderAt, windowWidth } from '../../test-utils'
import type { CashPlanData, FlowReport, SpendingReport } from '../../types'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn() } }
})
import { api } from '../../api/client'
import Overview from './Overview'

const close = {
  month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null,
  accounts: [
    { account_id: 2, name: 'Sam Current', has_balance: false, needs_statement: true, has_statement: false },
    { account_id: 1, name: 'Alex Current', has_balance: true, needs_statement: true, has_statement: true },
  ],
  balances_missing: 2, statements_missing: 1, payees_need_category: 1, done: 4, total: 7,
}
const flow: FlowReport = {
  start: '2026-11-01', end: '2026-11-30', months: 1, currency: 'GBP', total_in_minor: 735000,
  nodes: [
    { id: 'src:Alex salary', label: 'Alex salary', column: 0, group: null, value_minor: 390000 },
    { id: 'src:Sam salary', label: 'Sam salary', column: 0, group: null, value_minor: 345000 },
    { id: 'grp:housing', label: 'Bills and housing', column: 1, group: 'housing', value_minor: 271500 },
    { id: 'grp:everyday', label: 'Everyday spending', column: 1, group: 'everyday', value_minor: 169200 },
    { id: 'grp:saved', label: 'Saved and invested', column: 1, group: 'saved', value_minor: 294300 },
    { id: 'dst:everyday:Food', label: 'Food', column: 2, group: 'everyday', value_minor: 169200 },
    { id: 'dst:housing:Mortgage', label: 'Mortgage', column: 2, group: 'housing', value_minor: 271500 },
    { id: 'dst:saved:Left in accounts', label: 'Left in accounts', column: 2, group: 'saved', value_minor: 294300 },
  ],
  links: [
    { source: 'src:Alex salary', target: 'grp:housing', value_minor: 271500 },
    { source: 'src:Alex salary', target: 'grp:everyday', value_minor: 118500 },
    { source: 'src:Sam salary', target: 'grp:everyday', value_minor: 50700 },
    { source: 'src:Sam salary', target: 'grp:saved', value_minor: 294300 },
    { source: 'grp:housing', target: 'dst:housing:Mortgage', value_minor: 271500 },
    { source: 'grp:everyday', target: 'dst:everyday:Food', value_minor: 169200 },
    { source: 'grp:saved', target: 'dst:saved:Left in accounts', value_minor: 294300 },
  ],
}
const account = (id: number, name: string, extra = {}) => ({
  account_id: id, name, opening_minor: 100000, opening_as_of: '2026-11-30', buffer_minor: 50000, currency: 'GBP', native_opening_minor: null, fx_rate: null, fx_as_of: null,
  lowest_minor: 60000, lowest_before_minor: 60000, lowest_on: null, need_minor: 0, first_breach: null, closing_minor: 100000, events: [], ...extra,
})
const planner: CashPlanData = {
  as_of: '2026-11-30', currency: 'GBP', start: '2026-12-01', end: '2026-12-14', source_account_id: 1, shortfall_minor: 0, income_minor: 0, outgoings_minor: 0, notes: [], items: [],
  transfers: [{ from_account_id: 1, from_name: 'Alex Current', to_account_id: 3, to_name: 'Joint Bills', amount_minor: 22900, suggested_minor: 84000, by: '2026-12-10' }],
  accounts: [
    account(1, 'Alex Current'),
    account(3, 'Joint Bills', {
      lowest_before_minor: 27100, lowest_on: '2026-12-12', first_breach: '2026-12-12', need_minor: 22900,
      events: [
        { on: '2026-12-02', label: 'Council Tax', amount_minor: -16800, kind: 'item' },
        { on: '2026-12-12', label: 'Mortgage', amount_minor: -156500, kind: 'item' },
        { on: '2026-12-14', label: 'From Sam Current', amount_minor: 110000, kind: 'item' },
      ],
    }),
  ],
}
const spending = {
  currency: 'GBP', months: [{ month: '2026-11', income_minor: 0, spending_minor: 0, net_minor: 0 }],
  against_usual: { month: '2026-11', partial: false, categories: [{ category: 'Food', spending_minor: 61200, usual_minor: 56000, vs_usual_minor: 5200 }, { category: 'Kids', spending_minor: 18800, usual_minor: 19000, vs_usual_minor: -200 }, { category: 'Gifts', spending_minor: 4000, usual_minor: null, vs_usual_minor: null }] },
} as unknown as SpendingReport
const accounts = [
  { id: 1, institution_id: 1, institution: 'Bank', name: 'Joint Savings', type: 'savings', kind: 'asset', currency: 'GBP', status: 'active', liquid: true, closed_on: null, owners: [{ member_id: 1, member_name: 'Alex', share_bp: 5000 }, { member_id: 2, member_name: 'Sam', share_bp: 5000 }] },
]
const overview = {
  ...overviewFixture,
  as_of: '2026-11-30',
  kpis: { ...overviewFixture.kpis, change_vs_12_months_ago: 6_290_000 },
  accounts: overviewFixture.accounts.map((a) => ({ ...a, change_minor: a.account_id === 1 ? 78_100 : null })),
}

let handlers: Record<string, (path: string) => unknown>
const calls = () => vi.mocked(api.get).mock.calls.map((c) => String(c[0]))

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  localStorage.clear()
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-12-01T12:00:00'))
  handlers = {
    '/meta': () => metaFixture,
    '/members': () => membersFixture,
    '/close/status': () => close,
    '/reports/overview': (p) => (p.includes('view=member%3A2') || p.includes('view=member:2') ? { ...overview, kpis: { ...overview.kpis, net_worth: 25_494_100, change_vs_previous_month: 84_000 } } : overview),
    '/reports/flow': () => flow,
    '/planner': () => planner,
    '/reports/spending': () => spending,
    '/accounts': () => accounts,
    '/fx-rates': () => [{ id: 1, as_of: '2026-11-22', base: 'USD', quote: 'GBP', rate: '0.75', source: 'manual' }],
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

describe('Overview', () => {
  it('answers "better or worse off" first: net worth, its changes and what it splits into', async () => {
    renderAt(<Overview />)
    await screen.findByText('£114,101')
    const hero = screen.getByRole('region', { name: /Net worth/ })
    expect(within(hero).getByText('+£2,301 since the end of October')).toBeInTheDocument()
    expect(within(hero).getByText('+£62,900 in 12 months')).toBeInTheDocument()
    expect(within(hero).getByText('Owed').nextSibling).toHaveTextContent('£199,400')
    expect(within(hero).getByRole('link', { name: 'What it is made of' })).toHaveAttribute('href', '/accounts#made-of')
  })

  it('keeps the chart toggle and range in the address', async () => {
    const page = renderAt(<Overview />, '/?chart=both')
    await screen.findByText('£114,101')
    const hero = screen.getByRole('region', { name: /Net worth/ })
    expect(within(hero).getByRole('button', { name: 'Assets and owed' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(within(hero).getByRole('button', { name: '6M' }))
    expect(page.params().get('range')).toBe('6M')
    await waitFor(() => expect(calls().some((c) => c.startsWith('/reports/overview') && c.includes('start=2026-06-01'))).toBe(true))
    await userEvent.click(within(hero).getByRole('button', { name: 'Net worth' }))
    expect(page.params().get('chart')).toBeNull()
  })

  it('offers the same figures as a table', async () => {
    renderAt(<Overview />)
    await screen.findByText('£114,101')
    const hero = screen.getByRole('region', { name: /Net worth/ })
    await userEvent.click(within(hero).getByRole('button', { name: 'View as table' }))
    expect(within(hero).getByRole('table')).toHaveTextContent('£114,101.01')
  })

  it('says what needs the person, with the action that fixes it', async () => {
    renderAt(<Overview />)
    const banner = await screen.findByRole('region', { name: 'Things that need you' })
    await waitFor(() => expect(banner).toHaveTextContent('3 things need you.'))
    expect(banner).toHaveTextContent('Sam Current has no November statement yet, Euro Pot has no exchange rate, and the USD rate is 9 days old.')
    expect(within(banner).getByRole('link', { name: 'Close November' })).toHaveAttribute('href', '/inbox')
  })

  it('opens Money flow at the node or band you select', async () => {
    const page = renderAt(<Overview />)
    const tile = await screen.findByRole('region', { name: /Where November went/ })
    expect(tile).toHaveTextContent('£7,350 came in. Transfers between your own accounts are left out.')
    await userEvent.click(within(tile).getByRole('button', { name: /Everyday spending £1,692, 23%/ }))
    expect(page.location()).toBe('/flow?node=grp%3Aeveryday')
  })

  it('switches the flow tile between months and keeps the choice in the address', async () => {
    const page = renderAt(<Overview />)
    const tile = await screen.findByRole('region', { name: /Where November went/ })
    await userEvent.click(within(tile).getByRole('button', { name: 'October' }))
    expect(page.params().get('flow')).toBe('previous')
    await waitFor(() => expect(calls()).toContain('/reports/flow?period=previous'))
  })

  it('shows the month close as a ring with what is left', async () => {
    renderAt(<Overview />)
    const tile = await screen.findByRole('region', { name: /Close November/ })
    expect(within(tile).getByRole('img', { name: '4 of 7 accounts up to date' })).toBeInTheDocument()
    expect(tile).toHaveTextContent('Add the Sam Current statement')
    expect(tile).toHaveTextContent('Type 2 balances')
    expect(tile).toHaveTextContent('Name 1 payee')
    expect(within(tile).getByRole('link', { name: 'Carry on' })).toHaveAttribute('href', '/inbox')
  })

  it('shows what is coming up on the bills account, the dip and the suggested move', async () => {
    renderAt(<Overview />)
    const tile = await screen.findByRole('region', { name: /Coming up/ })
    expect(await within(tile).findByText('Council Tax')).toBeInTheDocument()
    expect(tile).toHaveTextContent('Joint Bills, next 14 days')
    expect(tile).toHaveTextContent('Joint Bills drops to £271, below its £500 buffer')
    expect(within(tile).getByRole('link', { name: 'Move £840 from Alex Current' })).toHaveAttribute('href', '/cash-plan?account=3')
    expect(within(tile).getByRole('link', { name: /Council Tax/ })).toHaveAttribute('href', '/cash-plan?account=3')
  })

  it('compares each category with a usual month, in words as well as bars', async () => {
    renderAt(<Overview />)
    const tile = await screen.findByRole('region', { name: /Spending against a usual month/ })
    const food = await within(tile).findByRole('meter', { name: 'Food' })
    expect(food).toHaveAttribute('aria-valuetext', '£612, +£52 vs usual')
    expect(tile).toHaveTextContent('−£2 vs usual')
    expect(tile).toHaveTextContent('no usual yet')
  })

  it('lists the biggest accounts as links, debts negative', async () => {
    renderAt(<Overview />)
    await screen.findByText('£114,101')
    const tile = await screen.findByRole('region', { name: /Biggest accounts/ })
    const rows = within(tile).getAllByRole('link').filter((l) => l.getAttribute('href')?.startsWith('/accounts/'))
    expect(rows[0]).toHaveAttribute('href', '/accounts/3')
    expect(within(tile).getByRole('link', { name: /Joint Savings/ })).toHaveTextContent('+£781')
    expect(within(tile).getByRole('link', { name: /Joint Savings/ })).toHaveTextContent(/Alex 50%, Sam 50%|AS/)
  })

  it('shows the original amount under the converted one in the biggest accounts', async () => {
    renderAt(<Overview />)
    await screen.findByText('£114,101')
    const tile = await screen.findByRole('region', { name: /Biggest accounts/ })
    expect(within(tile).getByRole('link', { name: /Sam USD/ })).toHaveTextContent('£1,500$2,000')
  })

  it('shows each person, and selecting one switches the page to them', async () => {
    renderAt(<Overview />)
    const tile = await screen.findByRole('region', { name: 'By person' })
    const sam = await within(tile).findByRole('link', { name: /Sam/ })
    expect(sam).toHaveAttribute('href', '/?view=member:2')
    expect(sam).toHaveTextContent('£254,941')
    expect(sam).toHaveTextContent('+£840')
  })

  it('asks for one person when the person switch says so', async () => {
    renderAt(<Overview />, '/?view=member:1')
    await screen.findByRole('region', { name: /Net worth/ })
    expect(calls().some((c) => c.startsWith('/reports/overview?view=member%3A1'))).toBe(true)
    expect(calls()).toContain('/reports/flow?period=latest&view=member%3A1')
  })

  it('keeps the rest of the page when one tile fails, and that tile can try again', async () => {
    let fail = true
    handlers['/planner'] = () => {
      if (fail) throw new ApiError(500, 'boom')
      return planner
    }
    renderAt(<Overview />)
    const tile = await screen.findByRole('region', { name: /Coming up/ })
    expect(await within(tile).findByText('Could not load this.')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: /Net worth/ })).toBeInTheDocument()
    fail = false
    await userEvent.click(within(tile).getByRole('button', { name: 'Try again' }))
    expect(await within(tile).findByText('Council Tax')).toBeInTheDocument()
  })

  it('says where to start when there are no accounts yet', async () => {
    handlers['/reports/overview'] = () => ({ ...overview, accounts: [] })
    handlers['/accounts'] = () => []
    renderAt(<Overview />)
    expect(await screen.findByRole('heading', { name: 'Set up Njord', level: 1 })).toBeInTheDocument()
    expect(screen.getByText('Four steps to see where your household’s money is and where it goes. Everything stays on this computer.')).toBeInTheDocument()
    expect(screen.getByText('Add your accounts').closest('li')).toHaveAttribute('aria-current', 'step')
    expect(screen.getByText('Add your household')).toHaveTextContent('(done)')
    expect(screen.getByRole('link', { name: 'Add an account by hand' })).toHaveAttribute('href', '/accounts?add=1')
  })

  it('the empty Overview links to /start', async () => {
    handlers['/reports/overview'] = () => ({ ...overview, accounts: [] })
    handlers['/accounts'] = () => []
    renderAt(<Overview />)
    expect(await screen.findByRole('link', { name: 'Start with your statements' })).toHaveAttribute('href', '/start')
  })

  describe('on a phone', () => {
    beforeEach(() => vi.stubGlobal('matchMedia', windowWidth(390)))

    it('keeps the essentials in order and lists the groups instead of the diagram', async () => {
      renderAt(<Overview />)
      expect(await screen.findByRole('heading', { name: 'Overview', level: 1 })).toBeInTheDocument()
      const tile = await screen.findByRole('region', { name: /Where November went/ })
      expect(within(tile).queryByRole('group')).not.toBeInTheDocument()
      expect(within(tile).getByRole('link', { name: /Everyday spending/ })).toHaveAttribute('href', '/flow?node=grp%3Aeveryday')
      expect(within(tile).getByRole('link', { name: 'See where each group went' })).toHaveAttribute('href', '/flow')
      expect(screen.queryByRole('region', { name: /Spending against a usual month/ })).not.toBeInTheDocument()
      expect(screen.queryByRole('region', { name: /Biggest accounts/ })).not.toBeInTheDocument()
      const close = await screen.findByRole('region', { name: /Close November/ })
      expect(close).toHaveTextContent('4/7 accounts up to date. Add the Sam Current statement, type 2 balances and name 1 payee.')
    })
  })
})
