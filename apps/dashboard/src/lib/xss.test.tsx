// Hostile text from files, banks and the API must reach the screen as text, never as markup.
// Every page that shows such text is rendered here with it (moved to the redesigned pages).
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), uploadMany: vi.fn(), delete: vi.fn() } }
})
import { api } from '../api/client'
import Accounts from '../pages/accounts/Accounts'
import MoneyFlow from '../pages/flow/MoneyFlow'
import CloseMonth from '../pages/inbox/CloseMonth'
import { forgetStatements } from '../pages/inbox/store'
import TransactionsPage from '../pages/transactions/TransactionsPage'
import { overviewFixture } from '../test-fixtures'
import { renderAt } from '../test-utils'

const SCRIPT = '<script>window.__pwned = 1</script>'
const IMG = '<img src=x onerror="window.__pwned=1">'
const LINK = '<a href="javascript:window.__pwned=1">click</a>'
const JSURL = 'javascript:window.__pwned=1'
const ATTR = '" onmouseover="window.__pwned=1" x="'
const HOSTILE = [SCRIPT, IMG, LINK, JSURL, ATTR]

declare global {
  interface Window { __pwned?: number }
}

function assertInert(container: HTMLElement) {
  expect(container.querySelector('script')).toBeNull()
  expect(container.querySelector('img')).toBeNull()
  expect(container.querySelector('iframe, object, embed, svg script')).toBeNull()
  for (const a of container.querySelectorAll('a')) {
    expect(a.getAttribute('href') ?? '').not.toMatch(/^\s*javascript:/i)
  }
  for (const el of container.querySelectorAll('*')) {
    for (const attr of Array.from(el.attributes)) {
      expect(attr.name.toLowerCase().startsWith('on')).toBe(false)
    }
  }
  expect(window.__pwned).toBeUndefined()
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const members = HOSTILE.slice(0, 2).map((h, i) => ({ id: i + 1, name: h }))
const owners = members.map((m) => ({ member_id: m.id, member_name: m.name, share_bp: 5000 }))

function serve(handlers: Record<string, (path: string) => unknown>) {
  const all: Record<string, (path: string) => unknown> = { '/meta': () => ({ is_demo: false, reporting_currency: 'GBP', version: 'x' }), '/members': () => members, '/close/status': () => ({}), ...handlers }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const key = Object.keys(all).sort((a, b) => b.length - a.length).find((k) => path === k || path.startsWith(`${k}?`))
    return key ? all[key](path) : []
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  forgetStatements()
  sessionStorage.clear()
  window.__pwned = undefined
})

describe('hostile text is rendered as text', () => {
  it('in account, institution and member names (Accounts)', async () => {
    const accounts = HOSTILE.map((h, i) => ({ id: i + 1, institution_id: 1, institution: h, name: h, currency: 'GBP', status: 'active', type: 'current', kind: 'asset', liquid: true, closed_on: null, owners }))
    serve({
      '/accounts': () => accounts,
      '/reports/overview': () => ({ ...overviewFixture, accounts: accounts.map((a) => ({ account_id: a.id, name: a.name, institution: a.institution, type: 'current', kind: 'asset', currency: 'GBP', native_balance: 100, gbp_balance: 100, last_as_of: '2026-11-30', stale: false, sparkline: [], liquid: true })) }),
      '/savings': () => [],
      '/fx-rates': () => [],
      '/markets': () => ({ holdings: [] }),
    })
    const { container } = renderAt(<Accounts />, '/accounts')
    await waitFor(() => expect(screen.getAllByText(SCRIPT).length).toBeGreaterThan(0))
    assertInert(container)
  })

  it('in flow labels, payees and payment descriptions (Money flow)', async () => {
    const node = (id: string, label: string, column: number, group: string | null) => ({ id, label, column, group, value_minor: 1000 })
    const focus = {
      start: '2026-11-01', end: '2026-11-30', months: 1, currency: 'GBP', total_in_minor: 1000, all_minor: 1000,
      node: node(`dst:everyday:${SCRIPT}`, SCRIPT, 2, 'everyday'),
      breadcrumb: [{ id: 'grp:everyday', label: 'Everyday spending', value_minor: 1000 }, { id: `dst:everyday:${SCRIPT}`, label: SCRIPT, value_minor: 1000 }],
      nodes: [node('grp:everyday', 'Everyday spending', 1, 'everyday'), node(`dst:everyday:${SCRIPT}`, SCRIPT, 2, 'everyday'), ...HOSTILE.map((h) => node(`pay:everyday:${SCRIPT}:${h}`, h, 3, 'everyday'))],
      links: [{ source: 'grp:everyday', target: `dst:everyday:${SCRIPT}`, value_minor: 1000 }, ...HOSTILE.map((h) => ({ source: `dst:everyday:${SCRIPT}`, target: `pay:everyday:${SCRIPT}:${h}`, value_minor: 200 }))],
    }
    serve({
      '/reports/flow': () => ({ ...focus, nodes: [node(`src:${IMG}`, IMG, 0, null), node('grp:everyday', 'Everyday spending', 1, 'everyday')], links: [{ source: `src:${IMG}`, target: 'grp:everyday', value_minor: 1000 }] }),
      '/reports/flow/focus': () => focus,
      '/reports/flow/detail': () => ({ node: focus.node, start: '2026-11-01', end: '2026-11-30', months: 1, currency: 'GBP', total_minor: 1000, count: 5, note: '', parts: [], payees: HOSTILE.map((h) => ({ payee: h, total_minor: 200, count: 1 })), transactions: HOSTILE.map((h, i) => ({ id: i, posted_on: '2026-11-15', account_name: h, description: h, payee: h, category: h, amount_minor: -200 })), truncated: false }),
      '/categories/suggestions': () => ({ categories: HOSTILE, payees: [] }),
    })
    const { container } = renderAt(<MoneyFlow />, `/flow?node=${encodeURIComponent(`dst:everyday:${SCRIPT}`)}&payee=${encodeURIComponent(ATTR)}`)
    await waitFor(() => expect(screen.getAllByText(new RegExp(escape(SCRIPT))).length).toBeGreaterThan(0))
    await waitFor(() => expect(screen.getAllByText(new RegExp(escape(LINK))).length).toBeGreaterThan(0))
    assertInert(container)
  })

  it('in transaction descriptions, categories, payees, rules and suggestions (Transactions and Spending)', async () => {
    const accounts = HOSTILE.map((h, i) => ({ id: i + 1, institution: h, name: h, currency: 'GBP', status: 'active', type: 'current', kind: 'asset', owners: [] }))
    const items = HOSTILE.map((h, i) => ({ id: i + 11, account_id: 1, posted_on: '2026-11-15', amount_minor: -1250, currency: 'GBP', description: h, payee: h, account_name: h, category: h, excluded: false }))
    const report = {
      currency: 'GBP', months: [{ month: '2026-11', income_minor: 250000, spending_minor: 1250, net_minor: 248750 }],
      categories: HOSTILE.map((h) => ({ category: h, spending_minor: 1250 })), average_monthly_spending_minor: 1250, months_with_data: 1,
      skipped_other_currency: 0, income_categories: HOSTILE.map((h) => ({ category: h, income_minor: 100 })),
      payees: HOSTILE.map((h) => ({ payee: h, spending_minor: 1250, count: 1 })), sources: [],
      partial_months: [], typical: { months: 1, income_minor: 250000, spending_minor: 1250, net_minor: 248750, total_net_minor: 248750, saving_rate_bp: 9950 },
      against_usual: { month: '2026-11', partial: false, categories: HOSTILE.map((h) => ({ category: h, spending_minor: 100, usual_minor: 90, vs_usual_minor: 10 })) },
    }
    serve({
      '/accounts': () => accounts,
      '/reports/spending': () => report,
      '/categories/suggestions': () => ({ categories: HOSTILE, payees: HOSTILE.map((h) => ({ payee: h, direction: 'out', count: 2, total_minor: 100, suggestion: h })) }),
      '/categories/rules': () => ({ rules: HOSTILE.map((h) => ({ payee: h, category: h, count: 1, total_minor: 100 })) }),
      '/transactions': () => ({ total: items.length, items }),
    })
    const first = renderAt(<TransactionsPage />, '/transactions')
    await waitFor(() => expect(screen.getAllByText(SCRIPT).length).toBeGreaterThan(0))
    assertInert(first.container)
    first.unmount()
    const second = renderAt(<TransactionsPage />, '/transactions/spending')
    await waitFor(() => expect(screen.getAllByText(SCRIPT).length).toBeGreaterThan(0))
    assertInert(second.container)
  })

  it('in import file names, account names and error messages from the API (Inbox)', async () => {
    const target = (h: string) => ({
      key: `${h}::x`, kind: h, file_account: h, account_id: 1, account_name: h, choices: [{ id: 7, name: h }],
      summary: { new: 1, duplicate: 0, error: 0, warnings: [h], can_commit: true, detail: h }, error: null,
    })
    serve({ '/close/status': () => ({ month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null, accounts: HOSTILE.map((h, i) => ({ account_id: i + 10, name: h, has_balance: false, needs_statement: true, has_statement: false })), balances_missing: 0, statements_missing: 5, payees_need_category: 0, done: 0, total: 5 }), '/accounts': () => [] })
    vi.mocked(api.uploadMany).mockResolvedValueOnce({ files: HOSTILE.map((h) => ({ name: h, error: h, targets: [target(h)] })) })
    const { container } = renderAt(<CloseMonth />, '/inbox?step=1')
    await userEvent.upload(await screen.findByLabelText(/Statements/), new File(['%PDF-1.4'], `${IMG}.pdf`, { type: 'application/pdf' }))
    await waitFor(() => expect(screen.getAllByText(new RegExp(escape(SCRIPT))).length).toBeGreaterThan(0))
    assertInert(container)
  })
})
