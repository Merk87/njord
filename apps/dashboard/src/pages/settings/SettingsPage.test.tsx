import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { membersFixture, metaFixture } from '../../test-fixtures'
import { renderAt, windowWidth } from '../../test-utils'

vi.mock('../../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api/client')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), delete: vi.fn() } }
})
const signOut = vi.fn()
vi.mock('../../auth', () => ({
  useAuth: () => ({ state: { status: 'authed', user: { id: 1, username: 'alex', member_id: 1, member_name: 'Alex' } }, signOut }),
}))
import { api } from '../../api/client'
import SettingsPage from './SettingsPage'

let meta = metaFixture
beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  meta = metaFixture
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/meta') return meta
    if (path === '/members') return membersFixture
    if (path === '/people') return [{ id: 1, name: 'Alex', sign_in: { id: 1, username: 'alex' }, accounts: 3, flows: 0 }, { id: 2, name: 'Sam', sign_in: null, accounts: 2, flows: 0 }]
    if (path.startsWith('/close/status')) return {}
    if (path === '/settings/currency') return { currency: 'GBP', missing: [] }
    if (path === '/settings/fetching') return { automatic: false }
    if (path === '/fx-rates') return [{ id: 1, as_of: '2026-01-01', base: 'USD', quote: 'GBP', rate: '0.80000000', source: 'manual' }]
    throw new Error(`unexpected ${path}`)
  })
})
afterEach(() => vi.unstubAllGlobals())
const at = (section = '') => renderAt(<SettingsPage />, `/settings${section ? `/${section}` : ''}`, '/settings/:section?')

describe('Settings', () => {
  it('lists the sections beside the content and keeps the section in the address', async () => {
    const page = at()
    const nav = await screen.findByRole('navigation', { name: 'Settings' })
    expect(within(nav).getByRole('link', { name: 'Household and people' })).toHaveAttribute('aria-current', 'page')
    expect(await screen.findByText('Signs in as alex · owns or shares 3 accounts')).toBeInTheDocument()
    await userEvent.click(within(nav).getByRole('link', { name: 'Exchange rates' }))
    expect(page.location()).toBe('/settings/rates')
  })

  it('lists Import formats, and opens it with the banks Njord has learned', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/imports/formats') return [{ id: 3, bank: 'Harbour', header: ['Date', 'Amount'], created_at: '2026-12-08T10:00:00', used: { files: 1, accounts: ['Joint Savings'] } }]
      if (path === '/meta') return meta
      if (path === '/members') return membersFixture
      if (path.startsWith('/close/status')) return {}
      throw new Error(`unexpected ${path}`)
    })
    const page = at()
    const nav = await screen.findByRole('navigation', { name: 'Settings' })
    await userEvent.click(within(nav).getByRole('link', { name: 'Import formats' }))
    expect(page.location()).toBe('/settings/formats')
    expect(await screen.findByText('Banks whose CSV Njord has learned')).toBeInTheDocument()
    expect(await screen.findByText('Harbour')).toBeInTheDocument()
  })

  it('is a list of sections on a phone, each its own page with a way back', async () => {
    vi.stubGlobal('matchMedia', windowWidth(390))
    const first = at()
    expect(await screen.findByRole('link', { name: /Your data/ })).toHaveAttribute('href', '/settings/data')
    first.unmount()
    at('data')
    expect(await screen.findByRole('heading', { name: 'Your data', level: 1 })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Settings' })).toHaveAttribute('href', '/settings')
  })

  it('switches the theme between matching the device, light and dark', async () => {
    at('appearance')
    const theme = await screen.findByRole('group', { name: 'Theme' })
    expect(within(theme).getByRole('button', { name: 'Match this device' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(within(theme).getByRole('button', { name: 'Dark' }))
    expect(localStorage.getItem('njord-theme')).toBe('dark')
    expect(screen.getByText(/Every total is shown in GBP/)).toBeInTheDocument()
  })

  it('changes the general currency after asking, then lists the rates it needs and fetches them on request', async () => {
    vi.mocked(api.put).mockResolvedValueOnce({ currency: 'EUR', missing: [{ currency: 'GBP', needed_from: '2025-01-31', rates_from: null }] })
    vi.mocked(api.post).mockResolvedValueOnce({ added: 480, errors: [] })
    at('appearance')
    const card = await screen.findByRole('region', { name: 'General currency' })
    expect(await within(card).findByText(/Every total is shown in GBP/)).toBeInTheDocument()
    await userEvent.selectOptions(within(card).getByLabelText('General currency'), 'EUR')
    await userEvent.click(within(card).getByRole('button', { name: 'Change the general currency' }))
    expect(within(card).getByText(/Show every total in EUR\?/)).toBeInTheDocument()
    expect(api.put).not.toHaveBeenCalled()
    await userEvent.click(within(card).getByRole('button', { name: 'Change to EUR' }))
    expect(api.put).toHaveBeenCalledWith('/settings/currency', { currency: 'EUR' })
    expect(await within(card).findByText(/GBP, needed from 31 Jan 2025/)).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Fetch the history' }))
    expect(api.post).toHaveBeenCalledWith('/fx-rates/fetch')
    expect(await within(card).findByRole('status')).toHaveTextContent('480 rates fetched.')
  })

  it('fetches rates and share prices automatically only when switched on, and says what that sends', async () => {
    vi.mocked(api.put).mockResolvedValueOnce({ automatic: true })
    at('rates')
    const group = await screen.findByRole('group', { name: 'Fetch rates and share prices' })
    expect(within(group).getByRole('button', { name: 'Only when I ask' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/Share prices send your tickers to Yahoo/)).toBeInTheDocument()
    await userEvent.click(within(group).getByRole('button', { name: 'Automatically' }))
    expect(api.put).toHaveBeenCalledWith('/settings/fetching', { automatic: true })
    await waitFor(() => expect(within(group).getByRole('button', { name: 'Automatically' })).toHaveAttribute('aria-pressed', 'true'))
  })

  it('records rates into the general currency, whichever it is', async () => {
    meta = { ...metaFixture, reporting_currency: 'EUR' }
    vi.mocked(api.post).mockResolvedValueOnce({})
    at('rates')
    await screen.findByText('0.80000000')
    expect(within(screen.getByLabelText('From currency')).queryByRole('option', { name: 'EUR' })).not.toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText('From currency'), 'GBP')
    await userEvent.type(screen.getByLabelText(/^Rate \(EUR per 1 unit\)/), '1.15')
    await userEvent.click(screen.getByRole('button', { name: /save rate/i }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/fx-rates', expect.objectContaining({ base: 'GBP', quote: 'EUR', rate: '1.15' })))
  })

  it('records an exchange rate and shows existing ones (moved)', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({})
    at('rates')
    expect(await screen.findByText('0.80000000')).toBeInTheDocument()
    await userEvent.clear(screen.getByLabelText('Date'))
    await userEvent.type(screen.getByLabelText('Date'), '2026-02-01')
    await userEvent.selectOptions(screen.getByLabelText('From currency'), 'EUR')
    await userEvent.type(screen.getByLabelText(/^Rate \(GBP per 1 unit\)/), '0.85')
    await userEvent.click(screen.getByRole('button', { name: /save rate/i }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/fx-rates', { as_of: '2026-02-01', base: 'EUR', quote: 'GBP', rate: '0.85' }))
  })

  it('deletes a wrong exchange rate only after a second, confirming click (moved)', async () => {
    vi.mocked(api.delete).mockResolvedValueOnce(undefined)
    at('rates')
    await screen.findByText('0.80000000')
    await userEvent.click(screen.getByRole('button', { name: /delete usd\/gbp rate of 1 jan 2026/i }))
    expect(api.delete).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: /confirm delete/i }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/fx-rates/1'))
  })

  it('drops letters and the minus in the rate field, and says it takes at most eight decimals (moved)', async () => {
    at('rates')
    const field = await screen.findByLabelText(/^Rate \(GBP per 1 unit\)/)
    await userEvent.type(field, '-0.79e1234567')
    expect(field).toHaveValue('0.791234567')
    expect(field).toHaveAttribute('inputmode', 'decimal')
    await userEvent.tab()
    expect(field).toHaveAccessibleDescription('At most 8 decimals')
  })

  it('offers the downloads and the backup command, never a passphrase field (moved)', async () => {
    at('data')
    expect(await screen.findByText('Everything stays on this computer.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /export json/i })).toHaveAttribute('href', '/api/export/json')
    expect(screen.getByRole('link', { name: /export csv/i })).toHaveAttribute('href', '/api/export/csv')
    // The same commands as the README, for both ways of installing.
    expect(screen.getByRole('button', { name: 'Copy: docker compose run --rm njord backup --out /data/backups/njord.njordbak' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Copy: apps/core/.venv/bin/python -m njord.cli backup --out ~/njord-backup.njordbak' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Copy: apps\/core\/\.venv\/bin\/python -m njord\.cli restore --from/ })).toBeInTheDocument()
    expect(screen.queryByLabelText(/passphrase/i)).not.toBeInTheDocument()
  })

  it('says how to leave the demo household when it is loaded', async () => {
    meta = { ...metaFixture, is_demo: true }
    at('data')
    expect(await screen.findByText('Removing the demo household')).toBeInTheDocument()
  })

  it('signs out', async () => {
    at('security')
    expect(await screen.findByText('Signed in as alex on this browser')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /sign out/i }))
    expect(signOut).toHaveBeenCalled()
  })
})
