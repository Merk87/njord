import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { membersFixture, metaFixture } from '../test-fixtures'
import { renderAt, windowWidth } from '../test-utils'

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
vi.mock('../auth', () => ({
  useAuth: () => ({ state: { status: 'authed', user: { id: 1, username: 'demo', member_id: 1, member_name: 'Alex' } }, signOut: vi.fn() }),
}))
import { api } from '../api/client'
import { AppShell } from '../components/shell/AppShell'
import { ErrorState } from '../components/ui'
import More from '../pages/More'
import SettingsPage from '../pages/settings/SettingsPage'
import { DEMO_BANNER, NOT_IN_DEMO, NOTHING_SAVED } from './mode'

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/meta') return metaFixture
    if (path === '/members') return membersFixture
    if (path.startsWith('/close/status')) return {}
    return []
  })
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})
const demo = () => vi.stubEnv('VITE_DEMO', '1')

describe('the demo build', () => {
  it('says on every page that this is a demo, with a way to the project', async () => {
    demo()
    renderAt(<AppShell>page</AppShell>)
    const banner = await screen.findByRole('note', { name: 'Demo' })
    expect(banner).toHaveTextContent(DEMO_BANNER)
    expect(screen.getByRole('link', { name: 'Get Njord on GitHub' })).toHaveAttribute('href', 'https://github.com/Merk87/njord')
  })

  it('does not offer to remove the demo household: the banner already says what it is', async () => {
    demo()
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/meta') return { ...metaFixture, is_demo: true }
      if (path === '/members') return membersFixture
      return path.startsWith('/close/status') ? {} : []
    })
    renderAt(<AppShell>page</AppShell>)
    expect(await screen.findByRole('note', { name: 'Demo' })).toBeInTheDocument()
    expect(await screen.findByText('page')).toBeInTheDocument()
    expect(screen.queryByText(/You are looking at the demo household/)).not.toBeInTheDocument()
  })

  it('skips to the content by moving focus, not by changing the address (the demo keeps its address after a #)', async () => {
    demo()
    const page = renderAt(<AppShell>page</AppShell>, '/flow?period=year', '/flow')
    await userEvent.click(await screen.findByRole('link', { name: 'Skip to content' }))
    expect(screen.getByRole('main')).toHaveFocus()
    expect(page.location()).toBe('/flow?period=year')
  })

  it('shows no banner in the real app', async () => {
    renderAt(<AppShell>page</AppShell>)
    expect(await screen.findByText('page')).toBeInTheDocument()
    expect(screen.queryByRole('note', { name: 'Demo' })).not.toBeInTheDocument()
  })

  it('shows why a tile is empty when the demo has no answer for it', () => {
    demo()
    render(<ErrorState onRetry={() => undefined} message={NOT_IN_DEMO} />)
    render(<ErrorState onRetry={() => undefined} />)
    for (const alert of screen.getAllByRole('alert')) expect(alert).toHaveTextContent(NOT_IN_DEMO)
    expect(screen.queryByText('Could not load this.')).not.toBeInTheDocument()
  })

  it('offers no downloads of the household data', async () => {
    demo()
    renderAt(<SettingsPage />, '/settings/data', '/settings/:section?')
    expect(await screen.findByText(NOTHING_SAVED)).toBeInTheDocument()
    expect(document.querySelector('a[href^="/api/"]')).toBeNull()
    expect(screen.getByRole('button', { name: 'Export JSON' })).toBeDisabled()
  })

  it('says how to get Njord for your own money, not how to remove a demo household nobody installed', async () => {
    demo()
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/meta') return { ...metaFixture, is_demo: true }
      if (path === '/members') return membersFixture
      return path.startsWith('/close/status') ? {} : []
    })
    renderAt(<SettingsPage />, '/settings/data', '/settings/:section?')
    expect(await screen.findByText('Use Njord with your own money')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Copy: docker compose up -d/ })).toBeInTheDocument()
    expect(screen.queryByText('Removing the demo household')).not.toBeInTheDocument()
  })

  it('explains phones and other devices without asking the computer anything', async () => {
    demo()
    renderAt(<SettingsPage />, '/settings/devices', '/settings/:section?')
    expect(await screen.findByText(/The demo shares nothing\./)).toBeInTheDocument()
    expect(vi.mocked(api.get).mock.calls.some(([path]) => String(path).startsWith('/host/'))).toBe(false)
  })

  it('has no sign-out: there is nobody to sign out', async () => {
    demo()
    renderAt(<SettingsPage />, '/settings/security', '/settings/:section?')
    expect(await screen.findByRole('heading', { name: 'Change your password' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()

    vi.stubGlobal('matchMedia', windowWidth(400))
    renderAt(<More />, '/more')
    expect(await screen.findByRole('link', { name: /Settings/ })).toBeInTheDocument()
    expect(screen.queryByText('Sign out')).not.toBeInTheDocument()
  })
})
