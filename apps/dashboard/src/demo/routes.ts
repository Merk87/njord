// The addresses a demo visitor can reach, for the crawl that records the demo's answers.
// Choices made with links are found by following the links on each page; choices made with a
// page's own controls (period, person, range, tab) are listed here from the pages' own option lists.
import { addMonths, monthEnd } from '../lib/dates'
import { ALL as ACCOUNT_TABS } from '../pages/account/AccountDetail'
import { DAYS } from '../pages/cashplan/DayByDay'
import { STEPS } from '../pages/inbox/CloseMonth'
import { FLOW_PERIODS } from '../pages/overview/FlowTile'
import { RANGES } from '../pages/overview/NetWorthTile'
import { YEARS } from '../pages/plan/ForecastCard'
import { SECTIONS } from '../pages/settings/SettingsPage'
import type { FlowFocus, FlowReport } from '../types'

export interface DemoFacts {
  today: string // YYYY-MM-DD, the demo's frozen today
  members: number[]
  accounts: { id: number; type: string }[]
  newestFlowMonth: string // YYYY-MM, the month Money flow opens on
  categories: string[]
}

const MONTHS_BACK = 12
const ACTIVITY_TYPES = ['current', 'savings', 'cash_isa', 'credit_card']

// One spelling per address: parameters sorted, encoded the way URLSearchParams writes them.
export function canonical(route: string): string {
  const at = route.indexOf('?')
  if (at < 0) return route
  const pairs = [...new URLSearchParams(route.slice(at + 1))].sort(([a, x], [b, y]) => (a < b ? -1 : a > b ? 1 : x < y ? -1 : x > y ? 1 : 0))
  const query = new URLSearchParams(pairs).toString()
  return query ? `${route.slice(0, at)}?${query}` : route.slice(0, at)
}

function route(path: string, params: Record<string, string | null | undefined> = {}): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v)
  return canonical(q.size ? `${path}?${q}` : path)
}

export function seedRoutes(f: DemoFacts): string[] {
  const views = [null, ...f.members.map((id) => `member:${id}`)]
  const thisMonth = f.today.slice(0, 7)
  const months = Array.from({ length: MONTHS_BACK + 1 }, (_, k) => addMonths(thisMonth, -k))
  const flowEnds = [null, ...Array.from({ length: MONTHS_BACK }, (_, k) => monthEnd(addMonths(f.newestFlowMonth, -(k + 1))))]
  const out: string[] = []
  const add = (path: string, params?: Record<string, string | null | undefined>) => out.push(route(path, params))

  for (const view of views) {
    for (const range of RANGES) for (const flow of FLOW_PERIODS) add('/', { view, range: range === '1Y' ? null : range, flow: flow === 'latest' ? null : flow })
    for (const period of [null, 'year']) for (const end of flowEnds) add('/flow', { view, period, end })
    for (const by of [null, 'person', 'institution']) add('/accounts', { view, by })
    add('/transactions', { view })
    add('/transactions', { view, needs: 'category' })
    for (const a of f.accounts) add('/transactions', { view, account: String(a.id) })
    for (const month of months) add('/transactions', { view, month })
    for (const category of f.categories) add('/transactions', { view, category })
    for (const m of [null, '6', '24']) add('/transactions/spending', { view, months: m })
  }
  for (const month of months) {
    for (const a of f.accounts) add('/transactions', { account: String(a.id), month })
    for (const category of f.categories) add('/transactions', { category, month })
  }
  add('/inbox')
  for (const step of STEPS) add('/inbox', { step })
  for (const month of months.slice(1, 4)) for (const step of [null, ...STEPS]) add('/inbox', { month, step })
  for (const a of f.accounts) {
    for (const tab of [null, ...ACCOUNT_TABS]) add(`/accounts/${a.id}`, { tab })
    if (ACTIVITY_TYPES.includes(a.type)) for (const month of months) add(`/accounts/${a.id}`, { tab: 'activity', month })
  }
  add('/markets')
  for (const days of [null, ...DAYS]) {
    add('/cash-plan', { days })
    for (const a of f.accounts.filter((x) => x.type === 'current')) add('/cash-plan', { account: String(a.id), days })
  }
  add('/plan')
  for (const years of YEARS) add('/plan', { tab: 'forecast', years })
  add('/plan', { tab: 'goals' })
  add('/plan', { tab: 'scheduled' })
  add('/settings')
  for (const s of SECTIONS) add(`/settings/${s.id}`)
  add('/more')
  return [...new Set(out)]
}

// Money flow, one level down from an address: every node of the chart, then every payee.
export function flowChildren(at: string, report: FlowReport | null, focus: FlowFocus | null): string[] {
  const [path, query = ''] = at.split('?')
  if (path !== '/flow') return []
  const params = new URLSearchParams(query)
  const node = params.get('node')
  if (params.get('payee')) return []
  const withParams = (set: Record<string, string>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(set)) next.set(k, v)
    return canonical(`/flow?${next}`)
  }
  if (!node) return (report?.nodes ?? []).map((n) => withParams({ node: n.id }))
  const nodes = focus?.nodes ?? []
  if (node.startsWith('dst:')) {
    const prefix = `pay:${node.slice(4)}:`
    return nodes.filter((n) => n.id.startsWith(prefix)).map((n) => withParams({ payee: n.id.slice(prefix.length) }))
  }
  return nodes.filter((n) => n.id !== node && /^(src|grp|dst):/.test(n.id)).map((n) => withParams({ node: n.id }))
}

// The app's own addresses among a page's links: no downloads, other sites or free-text searches.
export function linkRoutes(hrefs: string[]): string[] {
  const out = hrefs
    .filter((h) => h.startsWith('/') && !h.startsWith('//') && !h.startsWith('/api/') && !h.startsWith('/login'))
    .map((h) => h.split('#')[0])
    .filter((h) => !new URLSearchParams(h.split('?')[1] ?? '').has('q'))
    .map(canonical)
  return [...new Set(out)]
}
