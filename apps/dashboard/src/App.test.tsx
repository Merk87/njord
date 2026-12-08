import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ThemeProvider } from './theme'

vi.mock('./api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn() } }
})
import { api, ApiError } from './api/client'
import App from './App'
import { AuthProvider } from './auth'

const session = { user: { id: 1, username: 'alex', member_id: 1, member_name: 'Alex' }, csrf_token: 'tok' }

function mount(path = '/accounts') {
  return render(
    <ThemeProvider>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <App />
        </MemoryRouter>
      </AuthProvider>
    </ThemeProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/auth/me') return session
    if (path.startsWith('/snapshots')) return []
    return []
  })
})

describe('App', () => {
  it('shows the sign-in page when there is no session', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(new ApiError(401, 'Not signed in'))
    mount()
    expect(await screen.findByRole('button', { name: /sign in/i })).toBeInTheDocument()
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
  })

  it('shows the main navigation and the routed page once signed in', async () => {
    mount('/accounts')
    expect(await screen.findByRole('heading', { name: 'Accounts' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: /main/i })
    for (const name of ['Overview', 'Inbox', 'Accounts', 'Markets', 'Transactions', 'Cash plan', 'Plan']) {
      expect(within(nav).getByRole('link', { name })).toBeInTheDocument()
    }
    expect(within(nav).getByRole('link', { name: 'Accounts' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Settings' })).toHaveAttribute('href', '/settings')
  })

  it('has an address for Start with your statements', async () => {
    mount('/start')
    expect(await screen.findByRole('heading', { name: 'Start with your statements', level: 1 })).toBeInTheDocument()
  })

  it('has no sidebar', async () => {
    mount('/accounts')
    await screen.findByRole('heading', { name: 'Accounts' })
    expect(screen.getAllByRole('navigation', { name: /main/i })).toHaveLength(1)
    expect(within(screen.getByRole('navigation', { name: /main/i })).queryByRole('link', { name: 'Balances' })).not.toBeInTheDocument()
  })

  it('navigates between pages', async () => {
    mount('/accounts')
    await userEvent.click(await screen.findByRole('link', { name: 'Inbox' }))
    expect(await screen.findByRole('heading', { name: /^Close/, level: 1 })).toBeInTheDocument()
  })

  it('shows the Inbox count from the month-end status', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/auth/me') return session
      if (path === '/close/status') return { month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null, accounts: [], balances_missing: 2, statements_missing: 1, payees_need_category: 1, done: 4, total: 7 }
      return []
    })
    mount('/accounts')
    expect(await screen.findByRole('link', { name: 'Inbox, 4 new' })).toHaveAttribute('href', '/inbox')
  })

  it('sends the old cash plan address to the new one', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/auth/me') return session
      if (path.startsWith('/planner')) return new Promise(() => {})
      return []
    })
    mount('/cashplan')
    expect(await screen.findByRole('heading', { name: 'Cash plan' })).toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: /main/i })).getByRole('link', { name: 'Cash plan' })).toHaveAttribute('aria-current', 'page')
  })

  it('sends the old check-in and imports addresses to the right step of the Inbox', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/auth/me') return session
      if (path.startsWith('/close/status')) return { month: '2026-11', month_end: '2026-11-30', closed: false, closed_at: null, accounts: [], balances_missing: 0, statements_missing: 0, payees_need_category: 0, done: 7, total: 7 }
      return []
    })
    const first = mount('/checkin')
    expect(await screen.findByRole('region', { name: /Type the balances/ })).toBeInTheDocument()
    first.unmount()
    mount('/imports')
    expect(await screen.findByTestId('drop-zone')).toBeInTheDocument()
  })

  it('sends the old mortgages address to the one mortgage account', async () => {
    const one = { id: 7, institution_id: 1, institution: 'Bank', name: 'Home loan', type: 'mortgage', kind: 'liability', currency: 'GBP', status: 'active', liquid: false, closed_on: null, owners: [] }
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/auth/me') return session
      if (path === '/accounts') return [one]
      if (path.startsWith('/mortgages/7')) return new Promise(() => {})
      return []
    })
    mount('/mortgages')
    expect(await screen.findByRole('heading', { name: /Home loan/, level: 1 })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Repayment' })).toHaveAttribute('aria-selected', 'true')
  })

  it('has Markets as its own section in the main navigation', async () => {
    mount('/markets')
    expect(await screen.findByRole('heading', { name: 'Markets', level: 1 })).toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: /main/i })).getByRole('link', { name: 'Markets' })).toHaveAttribute('aria-current', 'page')
  })

  it('sends the old savings and balances addresses to Accounts', async () => {
    const first = mount('/savings')
    expect(await screen.findByRole('heading', { name: 'Accounts', level: 1 })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'By group' })).toHaveAttribute('aria-pressed', 'true')
    first.unmount()
    mount('/snapshots')
    expect(await screen.findByRole('heading', { name: 'Accounts', level: 1 })).toBeInTheDocument()
  })

  it('sends unknown paths to the overview', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/auth/me') return session
      if (path.startsWith('/reports/overview')) return new Promise(() => {})
      return []
    })
    mount('/nowhere')
    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument()
  })
})
