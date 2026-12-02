// Records the public demo: renders every page a visitor can reach, against the demo backend
// (scripts/demo_backend.py, synthetic data, this machine only), and saves every answer the pages
// asked for. Run by scripts/build_demo.sh with vitest.demo.config.ts; Node APIs, so it sits
// outside the app's type check.
//
// Environment: DEMO_API (http://127.0.0.1:PORT), DEMO_PASSWORD, DEMO_OUT (folder for the answers),
// VITE_DEMO_TODAY (the demo's today, which must be the backend's today).
import { act, cleanup, render } from '@testing-library/react'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { MemoryRouter } from 'react-router'
import { expect, it, vi } from 'vitest'
import App from '../src/App'
import { AuthProvider } from '../src/auth'
import { demoFileName, demoKey } from '../src/demo/key'
import { flowChildren, linkRoutes, seedRoutes } from '../src/demo/routes'
import { SEARCH_SUGGESTIONS } from '../src/pages/overview/Overview'
import { windowWidth } from '../src/test-utils'
import { ThemeProvider } from '../src/theme'
import type { FlowFocus, FlowReport } from '../src/types'

const API = process.env.DEMO_API ?? ''
const PASSWORD = process.env.DEMO_PASSWORD ?? ''
const OUT = process.env.DEMO_OUT ?? ''
const TODAY = process.env.VITE_DEMO_TODAY ?? ''
const MAX_ROUTES = 10_000
const WIDE = 1280
const COMPACT = 400
const PAGES = ['/', '/flow', '/inbox', '/accounts', '/markets', '/transactions', '/transactions/spending', '/cash-plan', '/plan', '/settings', '/more']

interface Answer {
  status: number
  body: unknown
}

const realFetch = globalThis.fetch
const answers = new Map<string, Answer>()
const problems: string[] = []
let cookie = ''
let pending = 0
let asked: string[] = [] // paths requested during the current visit

async function signIn() {
  const r = await realFetch(`${API}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: 'alex', password: PASSWORD }), // njord/demo.py USERNAME
  })
  if (!r.ok) throw new Error(`the demo sign-in failed (${r.status})`)
  cookie = r.headers.getSetCookie().map((c) => c.split(';')[0]).join('; ')
}

async function get(path: string): Promise<Answer> {
  const key = demoKey('GET', path)
  const known = answers.get(key)
  if (known) return known
  const r = await realFetch(`${API}/api${path}`, { headers: { Cookie: cookie } })
  const text = await r.text()
  let body: unknown = null
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    problems.push(`not JSON: ${path}`)
  }
  // The session's token means nothing in a static page; keep the shape, drop the value.
  if (path === '/auth/me' && body && typeof body === 'object') body = { ...body, csrf_token: 'demo' }
  if (r.status >= 500 || [401, 403, 405, 422].includes(r.status)) problems.push(`${r.status} ${path}`)
  const answer = { status: r.status, body }
  answers.set(key, answer)
  return answer
}

// What the app's fetch sees: answers from the backend, recorded; writes are a crawl bug.
async function appFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const url = input instanceof Request ? input.url : String(input)
  const method = (init?.method ?? 'GET').toUpperCase()
  if (!url.startsWith('/api/')) throw new Error(`the app asked for something other than the API: ${url}`)
  if (method !== 'GET') {
    problems.push(`a page wrote during the crawl: ${method} ${url}`)
    return new Response(JSON.stringify({ detail: 'demo' }), { status: 403 })
  }
  pending++
  try {
    const path = url.slice(4)
    asked.push(path)
    const a = await get(path)
    return new Response(a.status === 204 ? null : JSON.stringify(a.body), { status: a.status, headers: { 'Content-Type': 'application/json' } })
  } finally {
    pending--
  }
}

// Waits until the page has stopped asking for things.
async function settle() {
  let quiet = 0
  for (let i = 0; i < 600 && quiet < 3; i++) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10))
    })
    quiet = pending === 0 ? quiet + 1 : 0
  }
  if (pending > 0) problems.push('a page never finished loading')
}

async function visit(route: string, width: number): Promise<{ hrefs: string[]; asked: string[] }> {
  localStorage.clear()
  sessionStorage.clear()
  vi.stubGlobal('matchMedia', windowWidth(width))
  asked = []
  const view = render(
    <ThemeProvider>
      <AuthProvider>
        <MemoryRouter initialEntries={[route]}>
          <App />
        </MemoryRouter>
      </AuthProvider>
    </ThemeProvider>,
  )
  await settle()
  const hrefs = [...view.container.querySelectorAll('a[href]')].map((a) => a.getAttribute('href') ?? '')
  const seen = asked
  cleanup()
  return { hrefs, asked: seen }
}

// "Show 50 more" on a list of payments asks again with a bigger limit: record each step.
async function showMore(paths: string[]) {
  for (const p of paths.filter((x) => x.startsWith('/transactions?'))) {
    const [path, query] = p.split('?')
    const params = new URLSearchParams(query)
    const limit = Number(params.get('limit'))
    if (limit % 50 !== 0) continue // a probe such as limit=1, not a list a visitor pages through
    const total = (answers.get(demoKey('GET', p))?.body as { total?: number } | null)?.total ?? 0
    for (let next = limit + 50; limit && next - 50 < Math.min(total, 1000); next += 50) {
      params.set('limit', String(Math.min(next, 1000)))
      await get(`${path}?${params}`)
    }
  }
}

// The chart a Money flow address drew: its report, or the focus of its node.
function drawn(paths: string[]) {
  const body = (p: string) => answers.get(demoKey('GET', p))?.body
  const reports = paths.filter((p) => p.startsWith('/reports/flow?'))
  // With an end or a year, the page also asks for the newest month (for its "next" arrow): skip it.
  const chart = reports.find((p) => /[?&](end|period=year)/.test(p)) ?? reports[0]
  const focus = paths.find((p) => p.startsWith('/reports/flow/focus?'))
  return { report: (chart ? body(chart) : null) as FlowReport | null, focus: (focus ? body(focus) : null) as FlowFocus | null }
}

it('records every answer the demo needs', async () => {
  expect(API && PASSWORD && OUT && /^\d{4}-\d{2}-\d{2}$/.test(TODAY)).toBeTruthy()
  await signIn()
  vi.stubGlobal('fetch', appFetch)
  vi.spyOn(console, 'error').mockImplementation(() => undefined)
  vi.spyOn(console, 'warn').mockImplementation(() => undefined)

  const members = (await get('/members')).body as { id: number }[]
  const accounts = (await get('/accounts')).body as { id: number; type: string }[]
  const latest = (await get('/reports/flow?period=latest')).body as FlowReport
  const categories = ((await get('/categories/suggestions')).body as { categories: string[] }).categories
  // Answers a page asks for only after a click: the bank list and what an account holds (account
  // forms), and the searches offered under the search box.
  await get('/institutions')
  for (const a of accounts) await get(`/accounts/${a.id}/usage`)
  for (const q of SEARCH_SUGGESTIONS) await get(`/search?q=${encodeURIComponent(q)}`)
  const queue = seedRoutes({ today: TODAY, members: members.map((m) => m.id), accounts, newestFlowMonth: latest.end.slice(0, 7), categories })
  const seen = new Set(queue)

  for (let i = 0; i < queue.length; i++) {
    if (seen.size > MAX_ROUTES) throw new Error(`more than ${MAX_ROUTES} addresses: the crawl is running away`)
    const at = queue[i]
    const v = await visit(at, WIDE)
    await showMore(v.asked)
    const { report, focus } = drawn(v.asked)
    for (const next of [...linkRoutes(v.hrefs), ...flowChildren(at, report, focus)]) {
      if (!seen.has(next)) {
        seen.add(next)
        queue.push(next)
      }
    }
    if (i % 250 === 0) console.log(`crawl: ${i}/${queue.length} addresses, ${answers.size} answers`)
  }
  for (const at of PAGES) await visit(at, COMPACT)

  mkdirSync(OUT, { recursive: true })
  for (const [key, answer] of answers) writeFileSync(join(OUT, await demoFileName(key)), JSON.stringify(answer))
  writeFileSync(join(OUT, 'index.json'), JSON.stringify({ today: TODAY, addresses: queue.length, answers: [...answers.keys()].sort() }))
  console.log(`crawl: ${queue.length} addresses, ${answers.size} answers recorded`)
  expect(problems).toEqual([])
})
