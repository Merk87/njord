import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../api/client'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt, windowWidth } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
import { api } from '../../api/client'
import MoneyFlow from './MoneyFlow'

const n = (id: string, label: string, column: number, group: string | null, value_minor: number, extra = {}) => ({ id, label, column, group, value_minor, ...extra })
const report = (end = '2026-11-30') => ({
  start: `${end.slice(0, 7)}-01`, end, months: 1, currency: 'GBP', total_in_minor: 735000,
  nodes: [
    n('src:Alex salary', 'Alex salary', 0, null, 390000),
    n('src:Sam salary', 'Sam salary', 0, null, 345000),
    n('grp:housing', 'Bills and housing', 1, 'housing', 271500),
    n('grp:everyday', 'Everyday spending', 1, 'everyday', 169200),
    n('grp:saved', 'Saved and invested', 1, 'saved', 294300),
    n('dst:housing:Mortgage', 'Mortgage', 2, 'housing', 271500),
    n('dst:everyday:Food', 'Food', 2, 'everyday', 61200, { usual_minor: 56000, vs_usual_minor: 5200 }),
    n('dst:everyday:Transport', 'Transport', 2, 'everyday', 108000),
    n('dst:saved:Left in accounts', 'Left in accounts', 2, 'saved', 294300),
  ],
  links: [
    { source: 'src:Alex salary', target: 'grp:housing', value_minor: 271500 },
    { source: 'src:Alex salary', target: 'grp:everyday', value_minor: 118500 },
    { source: 'src:Sam salary', target: 'grp:everyday', value_minor: 50700 },
    { source: 'src:Sam salary', target: 'grp:saved', value_minor: 294300 },
    { source: 'grp:housing', target: 'dst:housing:Mortgage', value_minor: 271500 },
    { source: 'grp:everyday', target: 'dst:everyday:Food', value_minor: 61200 },
    { source: 'grp:everyday', target: 'dst:everyday:Transport', value_minor: 108000 },
    { source: 'grp:saved', target: 'dst:saved:Left in accounts', value_minor: 294300 },
  ],
})
const focusGroup = {
  ...report(), node: n('grp:everyday', 'Everyday spending', 1, 'everyday', 169200), all_minor: 735000, total_in_minor: 169200,
  breadcrumb: [{ id: 'grp:everyday', label: 'Everyday spending', value_minor: 169200 }],
  nodes: [
    n('src:Alex salary', 'Alex salary', 0, null, 118500),
    n('src:Sam salary', 'Sam salary', 0, null, 50700),
    n('grp:everyday', 'Everyday spending', 1, 'everyday', 169200),
    n('dst:everyday:Food', 'Food', 2, 'everyday', 61200, { usual_minor: 56000, vs_usual_minor: 5200 }),
    n('dst:everyday:Transport', 'Transport', 2, 'everyday', 108000, { usual_minor: 112000, vs_usual_minor: -4000 }),
  ],
  links: [
    { source: 'src:Alex salary', target: 'grp:everyday', value_minor: 118500 },
    { source: 'src:Sam salary', target: 'grp:everyday', value_minor: 50700 },
    { source: 'grp:everyday', target: 'dst:everyday:Food', value_minor: 61200 },
    { source: 'grp:everyday', target: 'dst:everyday:Transport', value_minor: 108000 },
  ],
}
const focusFood = {
  ...report(), node: n('dst:everyday:Food', 'Food', 2, 'everyday', 61200, { usual_minor: 56000, vs_usual_minor: 5200 }), all_minor: 735000, total_in_minor: 61200,
  breadcrumb: [{ id: 'grp:everyday', label: 'Everyday spending', value_minor: 169200 }, { id: 'dst:everyday:Food', label: 'Food', value_minor: 61200 }],
  nodes: [
    n('grp:everyday', 'Everyday spending', 1, 'everyday', 61200),
    n('dst:everyday:Food', 'Food', 2, 'everyday', 61200, { usual_minor: 56000, vs_usual_minor: 5200 }),
    n('pay:everyday:Food:Corner Grocer', 'Corner Grocer', 3, 'everyday', 25400),
    n('pay:everyday:Food:Fresco', 'Fresco', 3, 'everyday', 18000),
    n('pay:everyday:Food:Other payees', 'Other payees (6)', 3, 'everyday', 17800, { folded: 6 }),
  ],
  links: [
    { source: 'grp:everyday', target: 'dst:everyday:Food', value_minor: 61200 },
    { source: 'dst:everyday:Food', target: 'pay:everyday:Food:Corner Grocer', value_minor: 25400 },
    { source: 'dst:everyday:Food', target: 'pay:everyday:Food:Fresco', value_minor: 18000 },
    { source: 'dst:everyday:Food', target: 'pay:everyday:Food:Other payees', value_minor: 17800 },
  ],
}
const tx = (id: number, posted_on: string, amount_minor: number, account_name = 'Joint Bills') => ({ id, posted_on, account_name, description: 'Corner Grocer', category: 'Food', amount_minor })
const detailFood = {
  node: focusFood.node, start: '2026-11-01', end: '2026-11-30', months: 1, currency: 'GBP', total_minor: 61200, count: 14, note: '', parts: [],
  payees: [{ payee: 'Corner Grocer', total_minor: 25400, count: 5 }, { payee: 'Fresco', total_minor: 18000, count: 3 }],
  transactions: [], truncated: false,
}
const detailGrocer = { ...detailFood, total_minor: 12350, count: 2, payees: [{ payee: 'Corner Grocer', total_minor: 12350, count: 2 }], transactions: [tx(11, '2026-11-28', -5840), tx(10, '2026-11-18', -6510, 'Alex Current')] }

let handlers: Record<string, (path: string) => unknown>
const calls = () => vi.mocked(api.get).mock.calls.map((c) => String(c[0]))
const param = (path: string, key: string) => new URLSearchParams(path.split('?')[1]).get(key)

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  localStorage.clear()
  handlers = {
    '/meta': () => metaFixture,
    '/members': () => membersFixture,
    '/close/status': () => ({}),
    '/reports/flow': (p) => report(param(p, 'end') ?? '2026-11-30'),
    '/reports/flow/focus': (p) => {
      const node = param(p, 'node')
      if (node === 'grp:everyday') return focusGroup
      if (node === 'dst:everyday:Food') return focusFood
      throw new ApiError(404, 'no such node in this period')
    },
    '/reports/flow/detail': (p) => (param(p, 'payee') === 'Corner Grocer' ? detailGrocer : param(p, 'node') === 'dst:everyday:Food' ? detailFood : { ...detailFood, node: focusGroup.node, payees: [], count: 64 }),
    '/categories/suggestions': () => ({ categories: ['Eating out', 'Food', 'Transport'], payees: [] }),
  }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const key = Object.keys(handlers).sort((a, b) => b.length - a.length).find((k) => path === k || path.startsWith(`${k}?`))
    if (!key) throw new Error(`unexpected ${path}`)
    return handlers[key](path)
  })
  vi.mocked(api.put).mockResolvedValue({ ok: true })
})
afterEach(() => vi.unstubAllGlobals())

const chart = () => screen.getByRole('group', { name: /Select a node or band to follow it/ })
const trail = () => screen.getByRole('navigation', { name: 'Trail' })

describe('Money flow, all money', () => {
  it('says what it shows and draws every node with its amount', async () => {
    renderAt(<MoneyFlow />, '/flow')
    expect(await screen.findByText('Where November’s money came from and where it went. Transfers between your own accounts are left out.')).toBeInTheDocument()
    expect(within(chart()).getByRole('button', { name: 'Everyday spending £1,692, 23%' })).toBeInTheDocument()
    expect(within(chart()).getByRole('button', { name: 'Alex salary £3,900' })).toBeInTheDocument()
    expect(within(trail()).getByText('All money').closest('[aria-current]')).toHaveTextContent('£7,350')
    expect(screen.getByText('November 2026')).toBeInTheDocument()
  })

  it('explains a band on hover: share of its parent, of all money in, and against a usual month', async () => {
    const { container } = renderAt(<MoneyFlow />, '/flow')
    await screen.findByText('November 2026')
    const bands = [...container.querySelectorAll('path[aria-hidden="true"]')]
    for (const band of bands) {
      fireEvent.mouseEnter(band)
      if (screen.queryByRole('tooltip')?.textContent?.includes('Everyday spending → Food')) break
    }
    const tip = screen.getByRole('tooltip')
    expect(tip).toHaveTextContent('£612')
    expect(tip).toHaveTextContent('36% of everyday spending, 8% of all money in.')
    expect(tip).toHaveTextContent('£52 more than a usual November.')
    expect(tip).toHaveTextContent('Select to follow it')
  })

  it('follows a band to the node it leads to, as an address Back undoes', async () => {
    const page = renderAt(<MoneyFlow />, '/flow')
    await screen.findByText('November 2026')
    await userEvent.click(within(chart()).getByRole('button', { name: /Everyday spending/ }))
    expect(page.params().get('node')).toBe('grp:everyday')
    expect(await screen.findByRole('region', { name: 'Inside everyday spending' })).toHaveTextContent('2 categories, 64 payments')
    page.back()
    expect(page.params().get('node')).toBeNull()
    await waitFor(() => expect(within(chart()).getByRole('button', { name: /Everyday spending £1,692, 23%/ })).toBeInTheDocument())
  })

  it('offers the same flows as a table and remembers it for the session', async () => {
    const first = renderAt(<MoneyFlow />, '/flow')
    await screen.findByText('November 2026')
    await userEvent.click(screen.getByRole('button', { name: 'View as table' }))
    const table = screen.getByRole('table')
    expect(within(table).getByRole('row', { name: /Everyday spending Food £612.00 36%/ })).toBeInTheDocument()
    first.unmount()
    renderAt(<MoneyFlow />, '/flow')
    expect(await screen.findByRole('table')).toBeInTheDocument()
  })

  it('says so when a month has nothing, with a way to add a statement', async () => {
    handlers['/reports/flow'] = () => ({ ...report('2026-10-31'), total_in_minor: 0, nodes: [], links: [] })
    renderAt(<MoneyFlow />, '/flow?end=2026-10-31')
    expect(await screen.findByText('No money in or out recorded for October.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Add a statement' })).toHaveAttribute('href', '/inbox?step=1')
  })

  it('shows a failure with a retry', async () => {
    let fail = true
    handlers['/reports/flow'] = () => {
      if (fail) throw new ApiError(500, 'boom')
      return report()
    }
    renderAt(<MoneyFlow />, '/flow')
    expect(await screen.findByText('Could not load this.')).toBeInTheDocument()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('November 2026')).toBeInTheDocument()
  })

  it('asks for one person when the person switch says so', async () => {
    renderAt(<MoneyFlow />, '/flow?view=member:2&node=grp:everyday')
    await screen.findByRole('region', { name: 'Inside everyday spending' })
    expect(calls()).toContain('/reports/flow?period=latest&view=member%3A2')
    expect(calls()).toContain('/reports/flow/focus?node=grp%3Aeveryday&period=latest&view=member%3A2')
  })
})

describe('Money flow, levels', () => {
  it('draws a group with its categories, a list beside it and "vs usual"', async () => {
    renderAt(<MoneyFlow />, '/flow?node=grp:everyday')
    const list = await screen.findByRole('region', { name: 'Inside everyday spending' })
    expect(within(list).getByRole('button', { name: /Food.*36%.*£612.*\+£52 vs usual/ })).toBeInTheDocument()
    expect(within(trail()).getByRole('button', { name: 'All money £7,350' })).toBeInTheDocument()
    expect(within(trail()).getByText('Everyday spending').closest('[aria-current]')).toHaveTextContent('£1,692')
    expect(chart()).toHaveTextContent('+£52 vs usual')
  })

  it('keeps the list and the chart in step', async () => {
    const page = renderAt(<MoneyFlow />, '/flow?node=grp:everyday')
    const list = await screen.findByRole('region', { name: 'Inside everyday spending' })
    fireEvent.mouseEnter(within(list).getByRole('button', { name: /Food/ }))
    expect(within(chart()).getByRole('button', { name: 'Transport £1,080' })).toHaveAttribute('opacity', '0.25')
    expect(within(chart()).getByRole('button', { name: 'Food £612' })).toHaveAttribute('opacity', '1')
    await userEvent.click(within(list).getByRole('button', { name: /Food/ }))
    expect(page.params().get('node')).toBe('dst:everyday:Food')
  })

  it('draws a category with its payees, the small ones folded and counted', async () => {
    renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food')
    const list = await screen.findByRole('region', { name: 'Who was paid' })
    expect(within(list).getByRole('button', { name: /Corner Grocer.*5 payments/ })).toBeInTheDocument()
    expect(within(chart()).getByRole('button', { name: 'Other payees (6) £178' })).toBeInTheDocument()
    expect(within(trail()).getAllByRole('button').map((b) => b.textContent)).toEqual(['All money £7,350', 'Everyday spending £1,692'])
  })

  it('shows the server’s total for the payments, which counts each person’s share in a person view', async () => {
    handlers['/reports/flow/detail'] = () => ({ ...detailGrocer, total_minor: 6175 })
    renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food&payee=Corner%20Grocer&view=member:1')
    const list = await screen.findByRole('region', { name: 'Payments to Corner Grocer' })
    expect(list).toHaveTextContent('2 payments, £61.75.')
  })

  it('restores a payee level exactly from its address, with the payee highlighted', async () => {
    renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food&payee=Corner%20Grocer')
    const list = await screen.findByRole('region', { name: 'Payments to Corner Grocer' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(2)
    expect(list).toHaveTextContent('2 payments, £123.50. Change a category here and the flow redraws.')
    expect(within(chart()).getByRole('button', { name: 'Fresco £180' })).toHaveAttribute('opacity', '0.25')
    expect(within(trail()).getByText('Corner Grocer').closest('[aria-current]')).toHaveTextContent('£254')
  })

  it('reaches a payee from the keyboard and goes back up with Escape', async () => {
    const page = renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food')
    await screen.findByRole('region', { name: 'Who was paid' })
    await userEvent.tab()
    while (!chart().contains(document.activeElement)) await userEvent.tab()
    expect(document.activeElement).toHaveAccessibleName('Everyday spending £612')
    await userEvent.tab()
    expect(chart().contains(document.activeElement)).toBe(false)
    await userEvent.tab({ shift: true })
    await userEvent.keyboard('{ArrowRight}')
    expect(document.activeElement).toHaveAccessibleName('Food £612')
    await userEvent.keyboard('{ArrowRight}')
    expect(document.activeElement).toHaveAccessibleName('Corner Grocer £254')
    await userEvent.keyboard('{ArrowDown}')
    expect(document.activeElement).toHaveAccessibleName('Fresco £180')
    expect(screen.getByRole('tooltip')).toHaveTextContent('Fresco')
    await userEvent.keyboard('{Enter}')
    expect(page.params().get('payee')).toBe('Fresco')
    await waitFor(() => expect(chart().contains(document.activeElement)).toBe(true))
    await userEvent.keyboard('{Escape}')
    expect(page.params().get('payee')).toBeNull()
    await waitFor(() => expect(chart().contains(document.activeElement)).toBe(true))
    await userEvent.keyboard('{Escape}')
    expect(page.params().get('node')).toBe('grp:everyday')
  })

  it('goes back to any level from the trail', async () => {
    const page = renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food&payee=Corner%20Grocer')
    await screen.findByRole('region', { name: 'Payments to Corner Grocer' })
    await userEvent.click(within(trail()).getByRole('button', { name: /Everyday spending/ }))
    expect(page.params().get('node')).toBe('grp:everyday')
    expect(page.params().get('payee')).toBeNull()
  })
})

describe('Money flow, recategorising', () => {
  it('saves a new category, keeps the payment struck through with Undo, and redraws every level', async () => {
    renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food&payee=Corner%20Grocer')
    const list = await screen.findByRole('region', { name: 'Payments to Corner Grocer' })
    const before = calls().length
    await userEvent.selectOptions(within(list).getByRole('combobox', { name: 'Category for Corner Grocer on 28 Nov' }), 'Eating out')
    expect(api.put).toHaveBeenCalledWith('/transactions/11', { category: 'Eating out' })
    expect(await within(list).findByText('Moved to Eating out.')).toBeInTheDocument()
    expect(screen.getByText('Moved to Eating out. The flow has been redrawn.')).toBeInTheDocument()
    await waitFor(() => {
      const after = calls().slice(before)
      expect(after.some((c) => c.startsWith('/reports/flow?'))).toBe(true)
      expect(after.some((c) => c.startsWith('/reports/flow/focus?'))).toBe(true)
      expect(after.some((c) => c.startsWith('/reports/flow/detail?'))).toBe(true)
    })
    await userEvent.click(within(list).getByRole('button', { name: 'Undo' }))
    expect(api.put).toHaveBeenLastCalledWith('/transactions/11', { category: 'Food' })
    await waitFor(() => expect(within(list).queryByText('Moved to Eating out.')).not.toBeInTheDocument())
  })

  it('lets the Undo go after ten seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food&payee=Corner%20Grocer')
      const list = await screen.findByRole('region', { name: 'Payments to Corner Grocer' })
      fireEvent.change(within(list).getByRole('combobox', { name: 'Category for Corner Grocer on 28 Nov' }), { target: { value: 'Eating out' } })
      expect(await within(list).findByText('Moved to Eating out.')).toBeInTheDocument()
      await act(async () => {
        vi.advanceTimersByTime(10_100)
      })
      expect(within(list).queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('links to Transactions when only the newest payments are listed', async () => {
    handlers['/reports/flow/detail'] = () => ({ ...detailGrocer, count: 64, truncated: true })
    renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food&payee=Corner%20Grocer')
    const list = await screen.findByRole('region', { name: 'Payments to Corner Grocer' })
    expect(list).toHaveTextContent('Showing the newest 2 of 64.')
    expect(within(list).getByRole('link', { name: 'See all in Transactions' })).toHaveAttribute('href', '/transactions?category=Food&month=2026-11')
  })
})

describe('Money flow, changing the period', () => {
  it('keeps the level when the month changes', async () => {
    const page = renderAt(<MoneyFlow />, '/flow?node=grp:everyday')
    await screen.findByRole('region', { name: 'Inside everyday spending' })
    await userEvent.click(screen.getByRole('button', { name: 'Previous month' }))
    expect(page.params().get('end')).toBe('2026-10-31')
    expect(page.params().get('node')).toBe('grp:everyday')
    await waitFor(() => expect(calls()).toContain('/reports/flow/focus?node=grp%3Aeveryday&period=latest&end=2026-10-31'))
  })

  it('falls back to the nearest parent when the level is missing that month, and says so once', async () => {
    handlers['/reports/flow/focus'] = (p) => {
      if (param(p, 'end') === '2026-10-31' && param(p, 'node') === 'dst:everyday:Food') throw new ApiError(404, 'no such node in this period')
      return param(p, 'node') === 'grp:everyday' ? focusGroup : focusFood
    }
    const page = renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food')
    await screen.findByRole('region', { name: 'Who was paid' })
    await userEvent.click(screen.getByRole('button', { name: 'Previous month' }))
    expect(await screen.findByText('Nothing for Food in October, showing Everyday spending.')).toBeInTheDocument()
    expect(page.params().get('node')).toBe('grp:everyday')
    await userEvent.click(within(await screen.findByRole('region', { name: 'Inside everyday spending' })).getByRole('button', { name: /Transport/ }))
    expect(screen.queryByText(/Nothing for Food/)).not.toBeInTheDocument()
  })

  it('falls back from a payee with nothing that month to its category', async () => {
    handlers['/reports/flow/detail'] = (p) => (param(p, 'payee') ? { ...detailGrocer, count: 0, total_minor: 0, transactions: [] } : detailFood)
    const page = renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food&payee=Corner%20Grocer&end=2026-10-31')
    expect(await screen.findByText('Nothing for Corner Grocer in October, showing Food.')).toBeInTheDocument()
    expect(page.params().get('payee')).toBeNull()
    expect(page.params().get('node')).toBe('dst:everyday:Food')
  })

  it('does not go past the newest month, and switches to the last 12 months', async () => {
    const page = renderAt(<MoneyFlow />, '/flow?node=grp:everyday')
    await screen.findByText('November 2026')
    expect(screen.getByRole('button', { name: 'Next month' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Last 12 months' }))
    expect(page.params().get('period')).toBe('year')
    expect(page.params().get('node')).toBe('grp:everyday')
  })
})

describe('Money flow on a phone', () => {
  beforeEach(() => vi.stubGlobal('matchMedia', windowWidth(390)))

  it('lists the groups instead of drawing them, and each row goes deeper', async () => {
    const page = renderAt(<MoneyFlow />, '/flow')
    expect(await screen.findByText('£7,350')).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: /Select a node/ })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Everyday spending.*23% of money in.*£1,692/ }))
    expect(page.params().get('node')).toBe('grp:everyday')
    expect(await screen.findByRole('heading', { name: 'Everyday spending', level: 1 })).toBeInTheDocument()
    expect(screen.getByText('23% of money in, 64 payments')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Food.*\+£52 vs usual.*£612/ })).toBeInTheDocument()
  })

  it('shows the diagram on request, in a container that scrolls sideways', async () => {
    renderAt(<MoneyFlow />, '/flow')
    await userEvent.click(await screen.findByRole('button', { name: 'See it as a flow diagram' }))
    expect(screen.getByRole('group', { name: 'Money flow diagram' }).closest('.overflow-x-auto')).not.toBeNull()
  })

  it('changes a category in a sheet at the payee level', async () => {
    renderAt(<MoneyFlow />, '/flow?node=dst:everyday:Food&payee=Corner%20Grocer')
    await userEvent.click(await screen.findByRole('button', { name: /change the category of Corner Grocer on 28 Nov/ }))
    const sheet = screen.getByRole('dialog', { name: 'Category for Corner Grocer' })
    await userEvent.selectOptions(within(sheet).getByRole('combobox', { name: 'Category' }), 'Transport')
    expect(api.put).toHaveBeenCalledWith('/transactions/11', { category: 'Transport' })
  })
})
