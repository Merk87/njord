import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { monthLabel } from '../../components/spending/MonthlyChart'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt, windowWidth } from '../../test-utils'
import type { CategoryRules, CategorySuggestions, SpendingReport } from '../../types'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import TransactionsPage from './TransactionsPage'

const report: SpendingReport = {
  currency: 'GBP',
  months: [
    { month: '2026-09', income_minor: 1000000, spending_minor: 900000, net_minor: 100000 },
    { month: '2026-10', income_minor: 1200000, spending_minor: 1000000, net_minor: 200000 },
    { month: '2026-11', income_minor: 250000, spending_minor: 600000, net_minor: -350000 },
  ],
  categories: [
    { category: 'Uncategorised', spending_minor: 1800000 },
    { category: 'Bills', spending_minor: 60000 },
    { category: 'Shopping', spending_minor: 40000 },
  ],
  income_categories: [{ category: 'Rental Income', income_minor: 180000 }, { category: 'Uncategorised', income_minor: 2000000 }],
  payees: [{ payee: 'Barclays UK Mtges', spending_minor: 230000, count: 9 }, { payee: 'Thames Water', spending_minor: 7000, count: 10 }],
  sources: [{ payee: 'Acme Payroll Ltd', income_minor: 800000, count: 6 }],
  average_monthly_spending_minor: 830000, months_with_data: 3, skipped_other_currency: 1,
  internal_count: 200, internal_minor: 38000000,
  partial_months: ['2026-11'],
  typical: { months: 2, income_minor: 1100000, spending_minor: 950000, net_minor: 150000, total_net_minor: 300000, saving_rate_bp: 1364 },
}
const suggestions: CategorySuggestions = {
  categories: ['Bills', 'Housing', 'Rental Income'],
  payees: [
    { payee: 'Thames Water', direction: 'out', count: 10, total_minor: 70000, suggestion: 'Bills' },
    { payee: 'A Tenant', direction: 'in', count: 5, total_minor: 900000, suggestion: null },
  ],
}

const rules: CategoryRules = { rules: [{ payee: 'Acme Payroll Ltd', category: 'Salary', count: 12, total_minor: 9600000 }, { payee: 'Example Consulting', category: 'Income', count: 3, total_minor: 1950000 }] }

const withUsual = { ...report, internal_count: 4, internal_minor: 220000, against_usual: { month: '2026-10', partial: false, categories: [{ category: 'Food', spending_minor: 61200, usual_minor: 56000, vs_usual_minor: 5200 }] } }
const accounts = [
  { id: 1, institution: 'Northbank', name: 'Joint Bills', currency: 'GBP', status: 'active', type: 'current', kind: 'asset', liquid: true, closed_on: null, institution_id: 1, owners: [{ member_id: 1, member_name: 'Alex', share_bp: 5000 }, { member_id: 2, member_name: 'Sam', share_bp: 5000 }] },
  { id: 2, institution: 'Northbank', name: 'Sam Current', currency: 'GBP', status: 'active', type: 'current', kind: 'asset', liquid: true, closed_on: null, institution_id: 1, owners: [{ member_id: 2, member_name: 'Sam', share_bp: 10000 }] },
]
const item = (id: number, account_id: number, description: string, amount_minor: number, category: string | null) => ({ id, account_id, posted_on: '2026-11-15', amount_minor, currency: 'GBP', description, payee: description, account_name: accounts.find((a) => a.id === account_id)?.name, category, excluded: false })
const items = [item(11, 1, 'TESCO STORES', -1250, 'Groceries'), item(12, 2, 'PAYPAL *KX88', -2399, null)]

let handlers: Record<string, (path: string) => unknown>
const calls = () => vi.mocked(api.get).mock.calls.map((c) => String(c[0]))
beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  localStorage.clear()
  handlers = {
    '/meta': () => metaFixture,
    '/members': () => membersFixture,
    '/close/status': () => ({}),
    '/accounts': () => accounts,
    '/transactions': () => ({ total: 91, items }),
    '/categories/suggestions': () => suggestions,
    '/categories/rules': () => rules,
    '/reports/spending': () => withUsual,
  }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const key = Object.keys(handlers).sort((a, b) => b.length - a.length).find((k) => path === k || path.startsWith(`${k}?`))
    if (!key) throw new Error(`unexpected ${path}`)
    return handlers[key](path)
  })
  vi.mocked(api.put).mockResolvedValue({ updated: 3 })
})
afterEach(() => vi.unstubAllGlobals())

describe('Transactions', () => {
  it('lists payments with their account and category, and how many there are', async () => {
    renderAt(<TransactionsPage />, '/transactions')
    expect(await screen.findByText('91 transactions')).toBeInTheDocument()
    expect(screen.getByText('TESCO STORES')).toBeInTheDocument()
    expect(screen.getAllByText('Joint Bills').length).toBeGreaterThan(0)
    expect(screen.getByLabelText('Category for TESCO STORES')).toHaveValue('Groceries')
  })

  it('keeps every filter in the address and asks the server for exactly that', async () => {
    const page = renderAt(<TransactionsPage />, '/transactions')
    await screen.findByText('91 transactions')
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search payments' }), 'tesco{Enter}')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Account' }), '1')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Category' }), 'Bills')
    await userEvent.click(screen.getByRole('button', { name: 'Needs a category' }))
    expect(page.params().get('q')).toBe('tesco')
    expect(page.params().get('account')).toBe('1')
    expect(page.params().get('category')).toBe('Bills')
    expect(page.params().get('needs')).toBe('category')
    await waitFor(() => expect(calls()).toContain('/transactions?limit=50&account_id=1&q=tesco&category=Bills&needs_category=true'))
  })

  it('restores the filters from the address', async () => {
    renderAt(<TransactionsPage />, '/transactions?month=2026-11&needs=category')
    await screen.findByText('91 transactions')
    expect(calls()).toContain('/transactions?limit=50&month=2026-11&needs_category=true')
    expect(screen.getByRole('button', { name: 'Needs a category' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('shows 50 more at a time', async () => {
    renderAt(<TransactionsPage />, '/transactions')
    await userEvent.click(await screen.findByRole('button', { name: 'Show 41 more' }))
    await waitFor(() => expect(calls()).toContain('/transactions?limit=100'))
  })

  it('leaves a payment out of the reports with one click (moved)', async () => {
    renderAt(<TransactionsPage />, '/transactions')
    await userEvent.click(await screen.findByLabelText('Count TESCO STORES in reports'))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/transactions/11', { excluded: true }))
  })

  it('names the payees that need a category beside the list, applying the suggestions in one go', async () => {
    renderAt(<TransactionsPage />, '/transactions')
    const tile = await screen.findByRole('region', { name: /Needs a category/ })
    expect(tile).toHaveTextContent('A category you give a payee applies to all its payments, past and future.')
    const apply = await within(tile).findByRole('button', { name: /^Apply \d+ categor(y|ies)$/ })
    await userEvent.click(apply)
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/categories/rules/bulk', expect.anything()))
    expect(await screen.findByText(/applied to 3 payments/)).toBeInTheDocument()
  })

  it('applies every payee that has a category in one go, typed by hand or suggested', async () => {
    renderAt(<TransactionsPage />, '/transactions')
    const tile = await screen.findByRole('region', { name: /Needs a category/ })
    await userEvent.type(await within(tile).findByLabelText('Category for A Tenant'), 'Rental Income')
    await userEvent.click(within(tile).getByRole('button', { name: 'Apply 2 categories' }))
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith('/categories/rules/bulk', {
        rules: [
          { payee: 'Thames Water', category: 'Bills' },
          { payee: 'A Tenant', category: 'Rental Income' },
        ],
      }),
    )
  })

  it('saves a category picked from the list at once, and a typed one on Enter or on leaving', async () => {
    renderAt(<TransactionsPage />, '/transactions')
    const field = await screen.findByLabelText('Category for PAYPAL *KX88')
    field.focus()
    await userEvent.type(field, 'Bil')
    expect(api.put).not.toHaveBeenCalled() // typing alone saves nothing
    // A pick from the list replaces the text in one go: Chrome says so, WebKit sends a bare input event.
    fireEvent.input(field, { target: { value: 'Bills' } })
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/transactions/12', { category: 'Bills' }))
    expect(api.put).toHaveBeenCalledTimes(1)
    const tesco = screen.getByLabelText('Category for TESCO STORES')
    await userEvent.clear(tesco)
    await userEvent.type(tesco, 'Food{Enter}')
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/transactions/11', { category: 'Food' }))
  })

  it('opens the payees already named in a dialog', async () => {
    renderAt(<TransactionsPage />, '/transactions')
    await userEvent.click(await screen.findByRole('button', { name: 'Payees you have named (2)' }))
    expect(screen.getByRole('dialog', { name: 'Payees you have named' })).toHaveTextContent('Acme Payroll Ltd')
  })

  it('narrows the list to one person’s accounts and says so', async () => {
    renderAt(<TransactionsPage />, '/transactions?view=member:1')
    expect(await screen.findByText('1 of the newest 50 are in accounts Alex has a share of')).toBeInTheDocument()
    expect(screen.queryByText('PAYPAL *KX88')).not.toBeInTheDocument()
  })

  it('on a phone turns the side tile into a banner that opens a sheet', async () => {
    vi.stubGlobal('matchMedia', windowWidth(390))
    renderAt(<TransactionsPage />, '/transactions')
    await userEvent.click(await screen.findByRole('button', { name: /payees need a category\. Name them/ }))
    expect(screen.getByRole('dialog', { name: 'Payees that need a category' })).toBeInTheDocument()
  })
})

describe('Spending', () => {
  it('switches between the two views as addresses', async () => {
    const page = renderAt(<TransactionsPage />, '/transactions', '/transactions/*')
    await screen.findByText('91 transactions')
    await userEvent.click(screen.getByRole('button', { name: 'Spending' }))
    expect(page.location()).toBe('/transactions/spending')
  })

  it('leads with a typical month: income, spending and what is left (moved)', async () => {
    renderAt(<TransactionsPage />, '/transactions/spending')
    const typical = await screen.findByRole('group', { name: 'A typical month' })
    expect(typical).toHaveTextContent('Income a month£11,000')
    expect(typical).toHaveTextContent('Spending a month£9,500')
    expect(typical).toHaveTextContent('Left over a month+£1,500')
    expect(typical).toHaveTextContent('14% of income')
  })

  it('keeps the range in the address, says which months are faint and offers a table', async () => {
    const page = renderAt(<TransactionsPage />, '/transactions/spending')
    const card = await screen.findByRole('region', { name: /Money in and out, month by month/ })
    await userEvent.click(within(card).getByRole('button', { name: '24 months' }))
    expect(page.params().get('months')).toBe('24')
    await waitFor(() => expect(calls()).toContain('/reports/spending?months=24'))
    await userEvent.click(within(card).getByRole('button', { name: 'View as table' }))
    // The short month comes from the runtime's locale data ("Nov ’26" or "Nov 26"): ask the same formatter.
    expect(within(card).getByRole('table')).toHaveTextContent(`${monthLabel('2026-11')} (incomplete)`)
  })

  it('compares each category with a usual month and shows who the money goes to', async () => {
    renderAt(<TransactionsPage />, '/transactions/spending')
    const usual = await screen.findByRole('region', { name: /By category, October against usual/ })
    expect(within(usual).getByRole('meter', { name: 'Food' })).toHaveAttribute('aria-valuetext', '£612, +£52 vs usual')
    const who = screen.getByRole('region', { name: /Who you pay most/ })
    expect(who).toHaveTextContent('Barclays UK Mtges')
    await userEvent.click(within(who).getByRole('button', { name: 'Income' }))
    expect(screen.getByRole('region', { name: /Where income comes from/ })).toBeInTheDocument()
  })

  it('explains how the figures are made, own transfers included', async () => {
    renderAt(<TransactionsPage />, '/transactions/spending')
    expect(await screen.findByText(/4 movements between your own accounts \(£2,200\.00 moved\)/)).toBeInTheDocument()
  })
})
